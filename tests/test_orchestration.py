import asyncio
import json
from concurrent.futures import Future

import httpx
import pytest
from client import TestClient

from aaby.api import create_app
from aaby.contracts import Hint, RunRequest
from aaby.errors import AgentError
from aaby.openrouter import OpenRouterAgent, OpenRouterConfig
from aaby.orchestration import DemoWorkflow
from aaby.privacy import redact, redact_data
from aaby.store import Store


def turn(**changes):
    value = {"request_id": "r1", "message": "Нужен доступ к repo-alpha", "page": {
        "snapshot_id": "current", "url": "http://demo.invalid", "title": "test",
        "elements": [{"id": "open", "role": "button", "label": "Запросить доступ"}]}}
    value.update(changes)
    return RunRequest.model_validate(value)


class Knowledge:
    async def search(self, query):
        return [{"id": "doc", "text": 'Инструкция repo-alpha reader. {"secret": "nested-private"}'}]

    async def read(self, instruction_id):
        assert instruction_id == "doc"
        return (await self.search(""))[0]


def tool_call(name, args, call_id="c1"):
    return {"tool_calls": [{"type": "function", "id": call_id, "function": {
        "name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


def final(**updates):
    value = {"text": "Нажми кнопку", "status": "waiting_user",
             "highlight_element_id": "open", "source_ids": ["doc"]}
    value.update(updates)
    return {"content": json.dumps(value, ensure_ascii=False)}


def model_script(script, request=None, history=None, **context):
    emitted, sent = [], []
    async def run():
        def handler(req):
            body = json.loads(req.content)
            sent.append(body)
            assert "nested-private" not in req.content.decode()
            message = script.pop(0)
            return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls" if message.get("tool_calls") else "stop", "message": message}]})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            agent = OpenRouterAgent(OpenRouterConfig("fake", "test/model"), client, Knowledge())
            hint = await agent.respond(request or turn(), history or [], on_event=lambda k, v: emitted.append((k, v)), **context)
            return hint, emitted, sent
    return asyncio.run(run())


@pytest.mark.parametrize("key", ["secret", "password", "API-Key", "access_token", "clientSecret", "Authorization", "Cookie", "private_key", "refresh_token"])
def test_nested_structured_redaction(key):
    original = {"safe": [{key: {"nested": "private-value"}, "message": "keep"}], "encoded": json.dumps({key: "encoded-private"})}
    cleaned = redact_data(original)
    assert cleaned["safe"][0][key] == "[REDACTED]"
    assert cleaned["safe"][0]["message"] == "keep"
    assert "private-value" not in json.dumps(cleaned)
    assert "encoded-private" not in json.dumps(cleaned)
    assert original["safe"][0][key] == {"nested": "private-value"}
    assert "private-value" not in redact('prefix {"' + key + '": "private-value"} suffix')


def test_native_loop_updates_goal_and_resumes_context():
    hint, events, sent = model_script([
        tool_call("update_task", {"goal": "Только чтение repo-alpha", "plan": ["Найти инструкцию", "Запросить reader"]}),
        tool_call("search_instructions", {"query": "repo-alpha reader"}, "c2"),
        tool_call("read_instruction", {"instruction_id": "doc"}, "c3"), final(),
    ], history=[{"role": "user", "text": "Нужен доступ"}, {"role": "assistant", "text": "Какой?"}])
    assert hint.highlight_element_id == "open"
    assert len(sent) == 4
    assert sent[-1]["messages"][-1]["role"] == "tool"
    assert json.loads(sent[0]["messages"][1]["content"][0]["text"])["conversation"]["messages"][1]["text"] == "Какой?"
    state = [data for kind, data in events if kind == "task.updated"][-1]
    assert state["goal"] == "Только чтение repo-alpha"
    assert [c["kind"] for c in state["checkpoints"]] == ["instructions_found", "instruction_read", "guidance"]


def test_researcher_has_own_model_call_and_grounded_sources():
    hint, events, sent = model_script([
        tool_call("research_instructions", {"query": "repo-alpha reader"}),
        {"content": json.dumps({"summary": "Нужна роль reader", "source_ids": ["doc"]})}, final(),
    ])
    assert hint.source_ids == ["doc"]
    assert len(sent) == 3
    assert "tools" not in sent[1]
    assert "research.started" in [kind for kind, _ in events]
    assert "research.finished" in [kind for kind, _ in events]


@pytest.mark.parametrize("message,code", [
    (tool_call("execute_shell", {"command": "bad"}), "model_invalid_tool"),
    (tool_call("search_instructions", {"query": 42}), "model_invalid_tool"),
    (tool_call("search_instructions", {"query": "ok", "url": "bad"}), "model_invalid_tool"),
    (tool_call("get_access_request_status", {}), "service_context_required"),
    (final(status="completed"), "model_invalid_response"),
    (final(highlight_element_id="previous-snapshot-id", source_ids=[]), "model_invalid_target"),
])
def test_disallowed_tool_or_unverified_completion(message, code):
    with pytest.raises(AgentError, match=code):
        model_script([message])


def test_tool_loop_is_bounded():
    script = [tool_call("search_instructions", {"query": "access"}, str(i)) for i in range(6)]
    with pytest.raises(AgentError, match="agent_step_limit"):
        model_script(script)


def test_researcher_rejects_unknown_source():
    with pytest.raises(AgentError, match="research_invalid_response"):
        model_script([tool_call("research_instructions", {"query": "access"}),
                      {"content": '{"summary":"guess", "source_ids":["invented"]}'}])


@pytest.mark.parametrize("status,expected", [("submitted", "completed"), ("pending", "completed"),
                                              ("approved", "completed"), ("rejected", "needs_context")])
def test_service_evidence_establishes_result(status, expected):
    class Service:
        async def status(self, request_id, session_id):
            return {"request_id": request_id, "session_id": session_id, "resource": "repo-alpha", "role": "reader", "status": status}
    async def run():
        events = []
        agent = DemoWorkflow(Knowledge(), Service())
        hint = await agent.respond(turn(service_request_id="verified-id"), [], session_id="sid",
                                   on_event=lambda k, v: events.append((k, v)))
        assert hint.status == expected
        state = [d for k, d in events if k == "task.updated"][-1]
        assert state["service_result"]["request_id"] == "verified-id"
        assert state["checkpoints"][-1]["kind"] == "service_verified"
        if status in ("submitted", "pending"):
            assert "пока не выдан" in hint.text
    asyncio.run(run())


def test_sse_replays_journal_and_terminal_event_with_session_isolation(tmp_path):
    class Runtime:
        def submit(self, turn, history, **context):
            context["on_event"]("task.updated", {"goal": turn.message, "plan": ["find"], "checkpoints": []})
            context["on_event"]("tool.started", {"name": "search_instructions", "arguments": {"secret": "private"}})
            future = Future()
            future.set_result(Hint(snapshot_id="current", text="Уточни ресурс", status="needs_context"))
            return future
    path = str(tmp_path / "events.sqlite3")
    with TestClient(create_app(path, Runtime())) as client:
        sid = client.post('/v1/sessions').json()['id']
        root = f'/v1/sessions/{sid}/runs'
        result = client.post(root, json=turn().model_dump()).json()
        url = root + '/' + result['id'] + '/events'
        response = client.get(url)
        assert response.headers['content-type'].startswith('text/event-stream')
        assert 'event: task.updated' in response.text
        assert 'event: hint' in response.text
        assert 'event: run.succeeded' in response.text
        assert 'private' not in response.text
        ids = [int(line[4:]) for line in response.text.splitlines() if line.startswith('id: ')]
        assert ids == sorted(set(ids))
        replay = client.get(url, headers={'Last-Event-ID': str(ids[-2])})
        assert 'event: run.succeeded' in replay.text and 'event: hint' not in replay.text
        assert client.get(url, headers={'Last-Event-ID': str(ids[-1])}).text == ''
        assert client.get(url, headers={'Last-Event-ID': 'bad'}).status_code == 400
        stranger = client.post('/v1/sessions').json()['id']
        assert client.get(f'/v1/sessions/{stranger}/runs/{result["id"]}/events').status_code == 404
        state = client.get(f'/v1/sessions/{sid}').json()['task']
    assert Store(path).get_session(sid)['task'] == state
