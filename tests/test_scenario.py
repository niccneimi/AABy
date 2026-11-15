import asyncio
import json
import os
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from client import TestClient

from aaby.api import create_app
from aaby.contracts import Hint, RunRequest
from aaby.demo_service import create_demo_app
from aaby.errors import AgentError
from aaby.mcp_client import MCPService, connect_service, connect_knowledge
from aaby.migrate import copy_database
from aaby.store import DEFAULT_DATABASE_URL, Store
from live_server import serve


def request(message='Нужен доступ', request_id=None, service_request_id=None):
    return {"request_id": request_id or str(uuid4()), "message": message,
            "service_request_id": service_request_id, "page": {
                "snapshot_id": 's1', "url": 'http://demo.invalid', "title": 'test',
                "elements": [{"id": "open", "role": "button", "label": "Запросить доступ"}]}}


def test_full_scenario_with_real_http_and_stdio_mcp(tmp_path, monkeypatch):
    path = str(tmp_path / 'scenario.sqlite3')
    monkeypatch.setenv('AABY_DEMO_TOKEN', 'test-local-token')
    with serve(create_demo_app(path)) as demo_url:
        monkeypatch.setenv('AABY_DEMO_URL', demo_url)
        with TestClient(create_app(path)) as client:
            sid = client.post('/v1/sessions').json()['id']
            root = f'/v1/sessions/{sid}/runs'
            first = client.post(root, json=request()).json()
            events = client.get(root + '/' + first['id'] + '/events').text
            assert 'event: tool.finished' in events
            first = client.get(root + '/' + first['id']).json()
            assert first['state'] == 'succeeded', first
            assert first['response']['highlight_element_id'] == 'open'
            with httpx.Client(base_url=demo_url, headers={"Authorization": "Bearer demo-alice-token"}) as service:
                assert service.get('/').status_code == 200
                body = {'session_id': sid, 'resource': 'repo-alpha', 'role': 'reader'}
                result = service.post('/requests', json=body)
                assert result.status_code == 201
                rid = result.json()['request_id']
                assert service.get('/requests/' + rid, params={'session_id': sid}).status_code == 401
                assert service.get('/requests/' + rid, params={'session_id': 'stranger'},
                                   headers={'Authorization': 'Bearer test-local-token'}).status_code == 404
                assert service.post('/requests', json={**body, 'role': 'admin'}).status_code == 422
                assert service.post('/requests', json={**body, 'session_id': 'stranger'}).status_code == 404
            confirmed = client.post(root, json=request('Готово', service_request_id=rid)).json()
            events = client.get(root + '/' + confirmed['id'] + '/events').text
            final = client.get(root + '/' + confirmed['id']).json()
            assert final['state'] == 'succeeded', final
            assert final['response']['status'] == 'completed', final
            assert 'Доступ пока не выдан' in final['response']['text']
            assert 'service_verified' in events
            state = client.get(f'/v1/sessions/{sid}').json()
            assert state['task']['service_result']['request_id'] == rid
            assert state['task']['service_result']['status'] == 'submitted'
            assert len(state['messages']) == 4
            # Another conversation cannot use a real request ID belonging to this one.
            other = client.post('/v1/sessions').json()['id']
            wrong_root = f'/v1/sessions/{other}/runs'
            wrong = client.post(wrong_root, json=request('Готово', service_request_id=rid)).json()
            assert 'event: run.failed' in client.get(wrong_root + '/' + wrong['id'] + '/events').text
            assert client.get(f'/v1/sessions/{other}').json()['hints'] == []
        assert Store(path).get_session(sid)['task'] == state['task']


@pytest.mark.parametrize('payload,code', [
    (None, 'service_unavailable'), ('bad', 'service_invalid_response'),
    ({'request_id': 'wrong', 'session_id': 'sid', 'resource': 'repo-alpha', 'role': 'reader', 'status': 'submitted'}, 'service_invalid_response'),
])
def test_service_rejects_bad_mcp_responses(payload, code):
    class Session:
        async def call_tool(self, *args):
            return SimpleNamespace(isError=payload is None, content=[SimpleNamespace(type='text', text=json.dumps(payload))])
    with pytest.raises(AgentError, match=code):
        asyncio.run(MCPService(Session()).status('rid', 'sid'))


def test_instruction_read_over_real_mcp():
    async def run():
        async with connect_knowledge() as knowledge:
            doc = await knowledge.read('demo-access-v1')
            assert doc['synthetic'] is True
            with pytest.raises(AgentError, match='knowledge_unavailable'):
                await knowledge.read('absent')
    asyncio.run(run())


def test_database_copy_preserves_context_and_rejects_nonempty_target(tmp_path):
    old, new = str(tmp_path / 'old.sqlite3'), str(tmp_path / 'new.sqlite3')
    store = Store(old)
    sid = store.create_session()
    run, _ = store.create_run(sid, RunRequest.model_validate(request('Нужен доступ {"secret":"private-value"}')))
    store.record_event(sid, run['id'], 'task.updated', {'goal': 'Доступ', 'plan': ['Запросить'], 'checkpoints': []})
    store.finish_run(sid, run['id'], Hint(snapshot_id='s1', text='Уточни роль', status='needs_context'), None)
    copy_database(old, new)
    target = Store(new)
    assert target.get_session(sid) == store.get_session(sid)
    assert target.get_events(sid, run['id']) == store.get_events(sid, run['id'])
    assert 'private-value' not in json.dumps(target.get_session(sid))
    with pytest.raises(ValueError, match='empty'):
        copy_database(old, new)


@pytest.mark.skipif(not os.environ.get('AABY_TEST_DATABASE_URL'), reason='Set an isolated PostgreSQL test database URL')
def test_postgres_transactions_restart_and_session_serialization(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from sqlalchemy import delete, select
    from aaby.schema import metadata, events, hints, messages, runs, sessions, tasks
    url = os.environ['AABY_TEST_DATABASE_URL']
    store = Store(url)
    sid = store.create_session()
    try:
        body = RunRequest.model_validate(request())
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: store.create_run(sid, body), range(4)))
        assert sum(created for _, created in results) == 1
        rid = results[0][0]['id']
        assert len(store.get_messages(sid)) == 1
        with pytest.raises(__import__('aaby.store', fromlist=['RunConflict']).RunConflict, match='session_busy'):
            store.create_run(sid, RunRequest.model_validate(request(request_id='other')))
        store.record_event(sid, rid, 'task.updated', {'goal': 'Доступ', 'plan': ['Найти'], 'checkpoints': []})
        store.finish_run(sid, rid, Hint(snapshot_id='s1', text='Уточни роль', status='needs_context'), None)
        assert Store(url).get_session(sid) == store.get_session(sid)
        next_run, _ = store.create_run(sid, RunRequest.model_validate(request('Только чтение')))
        assert len(store.get_messages(sid, next_run['id'])) == 2
        store.interrupt_pending_runs()
        assert store.get_run(sid, next_run['id'])['error'] == 'run_interrupted'
        assert [e['event'] for e in store.get_events(sid, next_run['id'])][-1] == 'run.failed'
    finally:
        with store.connect() as db:
            ids = select(runs.c.id).where(runs.c.session_id == sid)
            db.execute(delete(events).where(events.c.run_id.in_(ids)))
            for table in (messages, hints, tasks, runs):
                db.execute(delete(table).where(table.c.session_id == sid))
            db.execute(delete(sessions).where(sessions.c.id == sid))

@pytest.mark.skipif(not os.environ.get('AABY_TEST_DATABASE_URL'), reason='Set an isolated PostgreSQL test database URL')
def test_sqlite_to_postgres_migration_and_sequence_reseed(tmp_path):
    import pg8000.dbapi
    from sqlalchemy.engine import make_url
    source = str(tmp_path / 'migration.sqlite3')
    old = Store(source)
    sid = old.create_session()
    body = RunRequest.model_validate(request())
    run, _ = old.create_run(sid, body)
    old.finish_run(sid, run['id'], Hint(snapshot_id='s1', text='Уточни роль', status='needs_context'), None)
    parsed = make_url(os.environ['AABY_TEST_DATABASE_URL'])
    admin = pg8000.dbapi.connect(user=parsed.username, password=parsed.password, host=parsed.host,
                                port=parsed.port or 5432, database=parsed.database)
    admin.autocommit = True
    database_name = 'aaby_copy_' + uuid4().hex
    target_url = make_url(os.environ['AABY_TEST_DATABASE_URL']).set(database=database_name).render_as_string(hide_password=False)
    target = None
    try:
        admin.cursor().execute('CREATE DATABASE ' + database_name)
        copy_database(source, target_url)
        target = Store(target_url)
        assert target.get_session(sid) == old.get_session(sid)
        assert target.get_events(sid, run['id']) == old.get_events(sid, run['id'])
        second, _ = target.create_run(sid, RunRequest.model_validate(request('Только чтение')))
        target.finish_run(sid, second['id'], Hint(snapshot_id='s1', text='Продолжим', status='waiting_user'), None)
        assert len(target.get_messages(sid)) == 4
        assert len(target.get_session(sid)['hints']) == 2
        assert target.get_events(sid, second['id'])[0]['id'] > old.get_events(sid, run['id'])[-1]['id']
    finally:
        if target:
            target.close()
        admin.cursor().execute('DROP DATABASE IF EXISTS ' + database_name)
        admin.close()
