"""Measure local operations and verify persisted history after restarting only our test API.

Requires the aaby-verification Compose project. Does not call the language model.
"""
import json
import os
import statistics
import subprocess
import time
from pathlib import Path

import httpx
from sqlalchemy import select, text
from xml.etree import ElementTree
from aaby.schema import access_requests
from aaby.store import Store


def main():
    headers={'Authorization':'Bearer demo-alice-token'}
    store=Store(os.environ['AABY_VERIFICATION_DATABASE_URL'])
    with store.connect() as db:
        sid=db.execute(select(access_requests.c.session_id).limit(1)).scalar_one()
        pg_version=db.execute(text('SHOW server_version')).scalar_one()
    store.close()
    with httpx.Client(base_url='http://127.0.0.1:8000',headers=headers,timeout=10) as client:
        health=client.get('/health').json()
        before=client.get('/v1/sessions/'+sid);before.raise_for_status()
        durations=[]
        for _ in range(20):
            start=time.perf_counter();response=client.post('/v1/sessions');response.raise_for_status()
            durations.append((time.perf_counter()-start)*1000)
    command=['docker','compose','-p','aaby-verification','-f','compose.yaml','-f','compose.verify.yaml','restart','api']
    subprocess.run(command,check=True,capture_output=True)
    for attempt in range(100):
        try:
            after=httpx.get('http://127.0.0.1:8000/v1/sessions/'+sid,headers=headers,timeout=2)
            if after.status_code==200: break
        except httpx.HTTPError: pass
        time.sleep(0.1)
    else: raise RuntimeError('Verification API did not recover')
    assert before.json()==after.json(), 'Conversation changed after restart'
    suite=ElementTree.parse('artifacts/reports/browser-real-tests.xml').getroot()
    browser_passed=bool(suite.findall('.//testcase')) and not suite.findall('.//failure') and not suite.findall('.//error')
    report={'mode':health['mode'],'model':'google/gemini-3.1-flash-lite','database':'PostgreSQL '+pg_version,
            'compose_project':'aaby-verification','isolated_from_main_project':True,'browser_real_test_passed':browser_passed,
            'history_and_task_survive_api_restart':True,'model_calls_in_this_measurement':0,
            'session_creation':{'samples':20,'median_ms':round(statistics.median(durations),2),
                                'p95_ms':round(sorted(durations)[18],2),'max_ms':round(max(durations),2)},
            'note':'Local engineering measurements; no user study or productivity improvement measured.'}
    Path('artifacts/reports/stack.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report))


if __name__=='__main__': main()
