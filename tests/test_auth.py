import asyncio
import json
from concurrent.futures import Future

import pytest
from fastapi.testclient import TestClient

from aaby.api import create_app
from aaby.auth import accounts_from_env
from aaby.contracts import Hint, RunRequest
from aaby.demo_service import create_demo_app
from aaby.errors import AgentError
from aaby.migrate import copy_database
from aaby.orchestration import DemoWorkflow, TaskContext
from aaby.store import Store

ALICE = {"Authorization": "Bearer demo-alice-token"}
BOB = {"Authorization": "Bearer demo-bob-token"}


def body():
    return {"request_id": "r1", "message": "Нужен доступ", "page": {
        "snapshot_id": "s1", "url": "https://demo.invalid", "title": "test", "elements": [],
    }}


class Runtime:
    def __init__(self):
        self.calls = []

    def submit(self, turn, history, **context):
        self.calls.append(context)
        future = Future()
        future.set_result(Hint(snapshot_id="s1", text="Уточни задачу", status="needs_context"))
        return future


def test_authentication_and_session_ownership_cover_all_routes(tmp_path):
    runtime = Runtime()
    with TestClient(create_app(str(tmp_path / "auth.sqlite3"), runtime)) as client:
        assert client.get("/health").status_code == 200
        for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic demo-alice-token"}):
            response = client.post("/v1/sessions", headers=headers)
            assert response.status_code == 401
            assert response.headers["www-authenticate"] == "Bearer"
        sid = client.post("/v1/sessions", headers=ALICE, json={"owner_id": "demo-bob"}).json()["id"]
        root = f"/v1/sessions/{sid}"
        run = client.post(root + "/runs", headers=ALICE, json=body()).json()
        assert runtime.calls[0]["allowed_instruction_ids"] == frozenset({"demo-access-v1", "demo-onboarding-v1"})
        for suffix in ("", "/runs/" + run["id"], "/runs/" + run["id"] + "/events"):
            assert client.get(root + suffix, headers=BOB).status_code == 404
            assert client.get(root + suffix).status_code == 401
            assert client.get(root + suffix, headers=ALICE).status_code == 200
        for suffix in ("/runs", "/turns"):
            assert client.post(root + suffix, headers=BOB, json=body()).status_code == 404
        assert len(runtime.calls) == 1
        own = client.post("/v1/sessions", headers=BOB).json()["id"]
        turn = body()
        del turn["request_id"]
        assert client.post(f"/v1/sessions/{own}/turns", headers=BOB, json=turn).status_code == 403
        assert client.get(f"/v1/sessions/{own}", headers=BOB).json()["messages"] == []


def test_demo_service_checks_user_ownership_and_operation_rights(tmp_path):
    path = str(tmp_path / "demo.sqlite3")
    store = Store(path)
    alice_sid = store.create_session("demo-alice")
    bob_sid = store.create_session("demo-bob")
    payload = {"session_id": alice_sid, "resource": "repo-alpha", "role": "reader"}
    with TestClient(create_demo_app(path)) as client:
        assert client.post("/requests", json=payload).status_code == 401
        assert client.post("/requests", headers=BOB, json=payload).status_code == 404
        assert client.post("/requests", headers=ALICE, json=payload).status_code == 201
        payload["session_id"] = bob_sid
        response = client.post("/requests", headers=BOB, json=payload)
        assert response.status_code == 403
        assert response.json()["error"] == "operation_forbidden"


def test_restricted_documents_never_reach_model_or_events():
    class Knowledge:
        reads = []

        async def search(self, query):
            return [{"id": "restricted", "text": "private-document-content"},
                    {"id": "public", "text": "public-content"}]

        async def read(self, instruction_id):
            self.reads.append(instruction_id)
            return {"id": instruction_id, "text": "public-content"}

    async def check():
        events = []
        knowledge = Knowledge()
        turn = RunRequest.model_validate(body())
        context = TaskContext(turn, [], knowledge, allowed_instruction_ids=frozenset({"public"}),
                              on_event=lambda k, v: events.append((k, v)))
        assert [d["id"] for d in await context.execute("search_instructions", {"query": "access"})] == ["public"]
        with pytest.raises(AgentError, match="knowledge_forbidden"):
            await context.execute("read_instruction", {"instruction_id": "restricted"})
        assert knowledge.reads == []
        assert (await context.execute("read_instruction", {"instruction_id": "public"}))["id"] == "public"
        assert "private-document-content" not in json.dumps(events)
        assert "restricted" not in context.documents
        hint = await DemoWorkflow(knowledge, None).respond(
            turn, [], allowed_instruction_ids=frozenset({"public"}))
        assert hint.source_ids == []
        assert hint.highlight_element_id is None
    asyncio.run(check())


def test_tokens_can_be_replaced_and_invalid_configuration_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("AABY_ALICE_TOKEN", "custom-private-token")
    assert "custom-private-token" not in repr(accounts_from_env())
    with TestClient(create_app(str(tmp_path / "tokens.sqlite3"), Runtime())) as client:
        assert client.post("/v1/sessions", headers=ALICE).status_code == 401
        assert client.post("/v1/sessions", headers={"Authorization": "Bearer custom-private-token"}).status_code == 201
    monkeypatch.setenv("AABY_BOB_TOKEN", "custom-private-token")
    with pytest.raises(ValueError):
        accounts_from_env()
    monkeypatch.setenv("AABY_BOB_TOKEN", "")
    with pytest.raises(ValueError):
        accounts_from_env()


def test_legacy_sessions_are_private_until_explicit_assignment(tmp_path):
    path = str(tmp_path / "legacy.sqlite3")
    store = Store(path)
    sid = store.create_session(owner_id=None)
    with TestClient(create_app(path, Runtime())) as client:
        assert client.get(f"/v1/sessions/{sid}", headers=ALICE).status_code == 404
        assert client.get(f"/v1/sessions/{sid}", headers=BOB).status_code == 404
    target = str(tmp_path / "assigned.sqlite3")
    copy_database(path, target, legacy_owner="demo-alice")
    with TestClient(create_app(target, Runtime())) as client:
        assert client.get(f"/v1/sessions/{sid}", headers=ALICE).status_code == 200
        assert client.get(f"/v1/sessions/{sid}", headers=BOB).status_code == 404
