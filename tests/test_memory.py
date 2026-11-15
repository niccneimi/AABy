from client import TestClient
import asyncio
import json
import sqlite3
from concurrent.futures import Future

import httpx
import pytest

from aaby.api import create_app
from aaby.contracts import Hint, RunRequest
from aaby.errors import AgentError
from aaby.memory import conversation_context
from aaby.openrouter import OpenRouterAgent, OpenRouterConfig
from aaby.store import Store


class RecordingRuntime:
    def __init__(self):
        self.calls = []

    def submit(self, turn, history, **context):
        future = Future()
        self.calls.append((turn, history, future))
        return future


def turn(message="Нужен доступ к repo-alpha", request_id="r1"):
    return {"request_id": request_id, "message": message, "page": {
        "snapshot_id": "s1", "url": "https://demo.invalid", "title": "test", "elements": [],
        "screenshot": {"mime_type": "image/png", "base64": "not-stored-image"},
    }}


def hint(text="Какой доступ нужен?"):
    return Hint(snapshot_id="s1", text=text, status="needs_context", mode="openrouter")


def test_conversation_survives_restart_and_reaches_next_run(monkeypatch, tmp_path):
    monkeypatch.setenv("AABY_AGENT_MODE", "openrouter")
    path = str(tmp_path / "db.sqlite3")
    runtime = RecordingRuntime()
    client = TestClient(create_app(path, runtime=runtime))
    sid = client.post("/v1/sessions").json()["id"]
    url = f"/v1/sessions/{sid}/runs"
    first = client.post(url, json=turn())
    assert runtime.calls[0][1] == []  # Current user message is not duplicated in model history.
    runtime.calls[0][2].set_result(hint())
    assert client.post(url, json=turn()).json()["id"] == first.json()["id"]
    session = client.get(f"/v1/sessions/{sid}").json()
    assert [m["role"] for m in session["messages"]] == ["user", "assistant"]
    assert [m["text"] for m in session["messages"]] == [turn()["message"], hint().text]
    assert all(m["run_state"] == "succeeded" for m in session["messages"])
    resumed = RecordingRuntime()
    restarted = TestClient(create_app(path, runtime=resumed))
    assert restarted.get(f"/v1/sessions/{sid}").json()["messages"] == session["messages"]
    restarted.post(url, json=turn("Только чтение", "r2"))
    assert resumed.calls[0][1] == session["messages"]
    resumed.calls[0][2].set_result(hint("Выбери роль для чтения"))
    other_sid = restarted.post("/v1/sessions").json()["id"]
    restarted.post(f"/v1/sessions/{other_sid}/runs", json=turn("Другая задача", "r3"))
    assert resumed.calls[1][1] == []
    assert len(restarted.get(f"/v1/sessions/{sid}").json()["messages"]) == 4


def test_failed_and_interrupted_turns_remain_without_fake_answers(monkeypatch, tmp_path):
    monkeypatch.setenv("AABY_AGENT_MODE", "openrouter")
    runtime = RecordingRuntime()
    path = str(tmp_path / "failed.sqlite3")
    client = TestClient(create_app(path, runtime=runtime))
    sid = client.post("/v1/sessions").json()["id"]
    url = f"/v1/sessions/{sid}/runs"
    client.post(url, json=turn())
    runtime.calls[0][2].set_exception(AgentError("model_timeout"))
    client.post(url, json=turn("Попробуй ещё", "r2"))
    assert runtime.calls[1][1][0]["error"] == "model_timeout"
    restarted = TestClient(create_app(path, runtime=RecordingRuntime()))
    messages = restarted.get(f"/v1/sessions/{sid}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "user"]
    assert [m["error"] for m in messages] == ["model_timeout", "run_interrupted"]


def test_redaction_and_no_image_persistence(tmp_path):
    path = str(tmp_path / "privacy.sqlite3")
    store = Store(path)
    sid = store.create_session()
    request = RunRequest.model_validate(turn("Нужен доступ token=private-user-value"))
    run, _ = store.create_run(sid, request)
    store.finish_run(sid, run["id"], hint("Ответ password=private-assistant-value"), None)
    store.finish_run(sid, run["id"], hint("Duplicate"), None)
    text = json.dumps(store.get_session(sid))
    assert "private-user-value" not in text
    assert "private-assistant-value" not in text
    assert len(store.get_messages(sid)) == 2
    data = (tmp_path / "privacy.sqlite3").read_bytes()
    assert b"not-stored-image" not in data
    assert b"private-user-value" not in data
    assert b"private-assistant-value" not in data


def test_demo_turn_persists_pair(tmp_path):
    path = str(tmp_path / "demo.sqlite3")
    client = TestClient(create_app(path))
    sid = client.post("/v1/sessions").json()["id"]
    payload = turn("Нужен доступ password=private-user-value")
    del payload["request_id"]
    assert client.post(f"/v1/sessions/{sid}/turns", json=payload).status_code == 200
    messages = TestClient(create_app(path)).get(f"/v1/sessions/{sid}").json()["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert "private-user-value" not in messages[0]["text"]


def test_demo_turn_cannot_interleave_with_pending_run(tmp_path):
    path = str(tmp_path / "busy.sqlite3")
    client = TestClient(create_app(path))
    sid = client.post("/v1/sessions").json()["id"]
    store = Store(path)
    store.create_run(sid, RunRequest.model_validate(turn()))
    payload = turn()
    del payload["request_id"]
    response = client.post(f"/v1/sessions/{sid}/turns", json=payload)
    assert response.status_code == 409
    assert response.json()["error"] == "session_busy"
    assert len(store.get_messages(sid)) == 1


def test_answer_and_run_completion_are_atomic(tmp_path):
    store = Store(str(tmp_path / "atomic.sqlite3"))
    sid = store.create_session()
    run, _ = store.create_run(sid, RunRequest.model_validate(turn()))
    with store.connect() as db:
        db.exec_driver_sql("""
            CREATE TRIGGER fail_assistant BEFORE INSERT ON messages
            WHEN NEW.role='assistant' BEGIN SELECT RAISE(ABORT, 'write failed'); END;
        """)
    with pytest.raises(__import__("sqlalchemy").exc.IntegrityError):
        store.finish_run(sid, run["id"], hint(), None)
    assert store.get_run(sid, run["id"])["state"] == "pending"
    assert store.get_session(sid)["hints"] == []
    assert len(store.get_messages(sid)) == 1
    with store.connect() as db:
        db.exec_driver_sql("DROP TRIGGER fail_assistant")
    store.finish_run(sid, run["id"], hint(), None)
    assert len(store.get_messages(sid)) == 2


def test_legacy_migration_is_idempotent(tmp_path):
    path = str(tmp_path / "legacy.sqlite3")
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE sessions(id TEXT PRIMARY KEY,status TEXT NOT NULL);
            CREATE TABLE hints(seq INTEGER PRIMARY KEY AUTOINCREMENT,session_id TEXT NOT NULL,
                response TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO sessions VALUES ('old','needs_context');
        """)
        db.execute("INSERT INTO hints(session_id,response) VALUES (?,?)", ("old", hint().model_dump_json()))
    first = Store(path).get_messages("old")
    assert len(first) == 1
    assert first[0]["role"] == "assistant"
    assert first[0]["text"] == hint().text
    assert Store(path).get_messages("old") == first


def test_history_is_bounded_and_keeps_initial_goal():
    history = [{"role": "user", "text": "Моя цель — получить доступ к repo-alpha"}]
    history += [{"role": "assistant" if i % 2 == 0 else "user", "text": str(i) + "x" * 1000}
                for i in range(100)]
    context = conversation_context(history)
    assert context["messages"][0]["text"] == history[0]["text"]
    assert context["messages"][-1]["text"] == history[-1]["text"]
    assert context["omitted_messages"] == len(history) - len(context["messages"])
    assert context["omitted_messages"] > 0
    assert len(json.dumps(context, ensure_ascii=False)) <= 24_000
    assert conversation_context([]) == {"messages": [], "omitted_messages": 0}
    old = [{"role": "assistant", "text": "Старая подсказка"}, {"role": "user", "text": "Новая цель"}]
    assert [m["text"] for m in conversation_context(old)["messages"]] == [m["text"] for m in old]


def test_model_and_knowledge_receive_user_and_assistant_history():
    history = [{"role": "user", "text": "Нужен доступ к repo-alpha token=private-value"},
               {"role": "assistant", "text": "Какой доступ нужен?"}]

    class Knowledge:
        async def search(self, query):
            assert "repo-alpha" in query
            assert "Только чтение" in query
            assert "private-value" not in query
            return []

    def handler(request):
        body = json.loads(request.content)
        context = json.loads(body["messages"][1]["content"][0]["text"])
        messages = context["conversation"]["messages"]
        assert [m["role"] for m in messages] == ["user", "assistant"]
        assert "repo-alpha" in messages[0]["text"]
        assert "private-value" not in request.content.decode()
        assert context["message"] == "Только чтение"
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": json.dumps({"text": "Продолжим с repo-alpha", "status": "needs_context",
                                   "highlight_element_id": None, "source_ids": []}),
        }}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            agent = OpenRouterAgent(OpenRouterConfig("test", "test/model"), client, Knowledge())
            request = RunRequest.model_validate(turn("Только чтение", "r2"))
            request.page.screenshot = None
            assert (await agent.respond(request, history)).text == "Продолжим с repo-alpha"
    asyncio.run(run())
