import asyncio
import json
from decimal import Decimal

import httpx
import pytest
from scripts.live_check import BudgetClient,MODEL,RESERVE


def test_budget_reserves_before_send_and_reconciles_cost(tmp_path):
    path=tmp_path/'budget.json'
    def handler(request):
        if request.method=='GET': return httpx.Response(200,json={'data':{'usage':0,'limit_remaining':5}})
        saved=json.loads(path.read_text())
        assert Decimal(saved['charged'])==RESERVE
        body=json.loads(request.content)
        assert body['provider']['max_price']['prompt']==0.25
        return httpx.Response(200,json={'usage':{'cost':0.001}})
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            budget=BudgetClient(client,'synthetic-key',path)
            await budget.post('https://openrouter.ai/api/v1/chat/completions',headers={},
                              json={'model':MODEL,'max_tokens':1200,'provider':{}},timeout=1)
            assert budget.state['charged']=='0.001'
            budget.state['charged']='0.49';budget.save()
            with pytest.raises(RuntimeError,match='ceiling'):
                await budget.post('https://openrouter.ai/api/v1/chat/completions',headers={},
                                  json={'model':MODEL,'max_tokens':1200,'provider':{}},timeout=1)
            assert 'synthetic-key' not in path.read_text()
    asyncio.run(check())


def test_rejected_requests_are_not_counted_as_generations(tmp_path):
    async def check():
        def handler(request):
            if request.method=='GET': return httpx.Response(200,json={'data':{'usage':0,'limit_remaining':5}})
            return httpx.Response(400,json={'error':{'message':'unsupported'}})
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            budget=BudgetClient(client,'synthetic-key',tmp_path/'b.json')
            await budget.post('https://openrouter.ai/api/v1/chat/completions',headers={},
                              json={'model':MODEL,'max_tokens':1200,'provider':{}},timeout=1)
            assert Decimal(budget.state['charged'])==0
    asyncio.run(check())


def test_runtime_uses_persistent_guard_when_enabled(monkeypatch,tmp_path):
    from contextlib import asynccontextmanager
    from aaby.runtime import AgentRuntime
    from aaby.openrouter import OpenRouterConfig
    from aaby.contracts import Turn,Hint
    @asynccontextmanager
    async def connector(): yield object()
    async def respond(self,turn,history,**context):
        assert isinstance(self.client,BudgetClient)
        return Hint(snapshot_id='s1',text='Уточни вопрос',status='needs_context')
    monkeypatch.setenv('AABY_SPEND_LIMIT_USD','0.49')
    monkeypatch.setenv('AABY_BUDGET_LEDGER',str(tmp_path/'ledger.json'))
    monkeypatch.setattr('aaby.runtime.OpenRouterAgent.respond',respond)
    runtime=AgentRuntime(OpenRouterConfig('synthetic-key',MODEL),connector=connector,service_connector=connector)
    try:
        result=runtime.submit(Turn(message='Вопрос',page={'snapshot_id':'s1','url':'http://demo.invalid','title':'test'}),[]).result(timeout=10)
        assert result.status=='needs_context'
    finally: runtime.close()


def test_budget_lock_refuses_concurrent_call_before_network(tmp_path):
    path=tmp_path/'ledger.json'
    path.with_suffix('.lock').write_text('busy')
    def forbidden(request): raise AssertionError('No network call permitted while locked')
    async def check():
        async with httpx.AsyncClient(transport=httpx.MockTransport(forbidden)) as client:
            budget=BudgetClient(client,'synthetic-key',path)
            with pytest.raises(RuntimeError,match='busy'):
                await budget.post('https://openrouter.ai/api/v1/chat/completions',headers={},
                                  json={'model':MODEL,'max_tokens':1200,'provider':{}},timeout=1)
    asyncio.run(check())
