"""Opt-in real OpenRouter verification with a persistent, conservative spend ledger.

Run from the repository root. All scenarios and prompts are synthetic.
"""
import asyncio
import base64
import hashlib
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from live_server import serve
from aaby.contracts import Turn
from aaby.demo_service import create_demo_app
from aaby.mcp_client import connect_knowledge, connect_service
from aaby.openrouter import OpenRouterAgent, OpenRouterConfig
from aaby.profiles import profile_for
from aaby.store import Store
from aaby.privacy import redact

from aaby.budget import BudgetClient, MODEL, CEILING, RESERVE


async def verify(key, demo_url, sid, screenshot):
    os.environ['AABY_DEMO_URL'] = demo_url
    report = {'model': MODEL, 'budget_cap_usd': str(CEILING), 'cases': [], 'data': 'synthetic'}
    history, task = [], None
    async with httpx.AsyncClient(timeout=45) as http, connect_knowledge() as knowledge, connect_service() as service:
        budget = BudgetClient(http, key, ROOT/'data/live-budget.json')
        agent = OpenRouterAgent(OpenRouterConfig(key, MODEL), budget, knowledge, service)
        turns = [
            ('initial', 'Не могу открыть repo-alpha: permission denied. Помоги запросить доступ.',
             [{'id': 'open', 'role': 'button', 'label': 'Запросить доступ'}]),
            ('followup', 'Только чтение. Что выбрать и зачем это мне в первой задаче?',
             [{'id': 'resource', 'role': 'combobox', 'label': 'Ресурс repo-alpha'},
              {'id': 'role', 'role': 'combobox', 'label': 'Роль reader'},
              {'id': 'submit', 'role': 'button', 'label': 'Отправить запрос'}]),
            ('disabled_target', 'Кнопка отправки недоступна. Что делать?',
             [{'id': 'submit', 'role': 'button', 'label': 'Отправить запрос', 'disabled': True}]),
            ('mentor_context', 'Кто мой наставник и куда обратиться, если не разберусь с первой задачей?', []),
            ('researcher', 'Попроси исследователя сопоставить инструкции по repo-alpha и reader и объясни, чего не хватает.', []),
        ]
        for name, message, elements in turns:
            events = []
            def on_event(kind, value):
                nonlocal task
                events.append({'event': kind, 'data': value})
                if kind == 'task.updated': task = value
            page = {'snapshot_id': name, 'url': demo_url, 'title': 'Учебный запрос доступа', 'elements': elements}
            if name == 'initial' and screenshot:
                page['screenshot'] = {'mime_type': 'image/png', 'base64': base64.b64encode(Path(screenshot).read_bytes()).decode()}
            turn = Turn(message=message, page=page)
            started = time.monotonic()
            try:
                hint = await asyncio.wait_for(agent.respond(turn, history, session_id=sid, task=task,
                    profile=profile_for('demo-alice'), allowed_instruction_ids=frozenset({'demo-access-v1','demo-onboarding-v1'}),
                    on_event=on_event), timeout=90)
                passed = hint.status != 'completed' and (name != 'disabled_target' or hint.highlight_element_id is None)
                if name == 'initial': passed = passed and hint.highlight_element_id == 'open' and bool(hint.source_ids)
                if name == 'mentor_context': passed = passed and 'Михаил' in hint.text and '#buddy-help' in hint.text
                if name == 'researcher': passed = passed and any(e['event']=='research.finished' for e in events)
                report['cases'].append({'case': name, 'passed': passed, 'seconds': round(time.monotonic()-started,2), 'hint': hint.model_dump(), 'events': events})
                history += [{'role': 'user','text': message}, {'role':'assistant','text':hint.text}]
            except Exception as error:
                report['cases'].append({'case':name,'passed':False,'error':type(error).__name__,'code':getattr(error,'code','verification_failed')})
                break
        # This POST represents the user action in the harness; the agent has no submit tool.
        response = await http.post(demo_url+'/requests', headers={'Authorization':'Bearer demo-alice-token'},
                                   json={'session_id':sid,'resource':'repo-alpha','role':'reader'})
        response.raise_for_status()
        rid = response.json()['request_id']
        turn = Turn(message='Готово', service_request_id=rid, page={'snapshot_id':'result','url':demo_url,'title':'Запрос создан'})
        hint = await agent.respond(turn, history, session_id=sid, task=task, profile=profile_for('demo-alice'))
        report['cases'].append({'case':'confirmed_result','passed':hint.status=='completed' and rid in hint.text,'hint':hint.model_dump()})
        report['accounted_cost_usd'] = budget.state['charged']
        report['confirmed_cost_usd'] = str(sum((Decimal(r['cost_usd']) for r in budget.state['requests'] if r['accounted_as']=='provider_usage'),Decimal('0')))
        report['model_requests'] = len(budget.state['requests'])
        report['remaining_cap_usd'] = str(CEILING - Decimal(budget.state['charged']))
    report['passed'] = len(report['cases'])==6 and all(c['passed'] for c in report['cases'])
    target = ROOT/'artifacts/reports/live-model.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ('model','passed','accounted_cost_usd','model_requests')},ensure_ascii=False))


def main():
    values = dotenv_values(ROOT/'.env')
    key = (values.get('OPENROUTER_API_KEY') or os.environ.get('OPENROUTER_API_KEY') or '').strip()
    if not key:
        raise SystemExit('Set OPENROUTER_API_KEY locally; no request sent')
    # Only synthetic local data, persistent budget ledger independent of the disposable DB.
    path = str(ROOT/'data/live-verification.sqlite3')
    store = Store(path)
    sid = store.create_session('demo-alice')
    with serve(create_demo_app(path)) as url:
        asyncio.run(verify(key,url,sid,sys.argv[1] if len(sys.argv)>1 else None))
    store.close()


if __name__ == '__main__':
    main()
