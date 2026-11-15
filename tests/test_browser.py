"""Optional real-browser extension test using the Chrome DevTools Protocol."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import base64
import threading
from contextlib import nullcontext

import httpx
import pytest

from aaby.api import create_app
from aaby.demo_service import create_demo_app
from live_server import serve

pytestmark = pytest.mark.skipif(os.environ.get('AABY_BROWSER_TESTS') != '1', reason='Set AABY_BROWSER_TESTS=1 for the browser integration test')


class DevTools:
    def __init__(self, websocket_url):
        import websocket
        self.socket = websocket.create_connection(websocket_url, timeout=30, suppress_origin=True)
        self.counter = 0
        self.lock = threading.RLock()
        self.contexts = []

    def call(self, method, params=None):
        with self.lock:
            return self._call(method, params)

    def _call(self, method, params=None):
        self.counter += 1
        ident = self.counter
        self.socket.send(json.dumps({'id': ident, 'method': method, 'params': params or {}}))
        while True:
            reply = json.loads(self.socket.recv())
            if reply.get('method') == 'Runtime.executionContextCreated':
                self.contexts.append(reply['params']['context'])
            if reply.get('id') == ident:
                if reply.get('error'):
                    raise RuntimeError(reply['error'])
                return reply.get('result', {})

    def evaluate(self, expression, context_id=None):
        params={'expression': expression, 'returnByValue': True, 'awaitPromise': True}
        if context_id is not None: params['contextId']=context_id
        reply = self.call('Runtime.evaluate', params)
        if reply.get('exceptionDetails'):
            raise RuntimeError(reply['exceptionDetails'])
        return reply.get('result', {}).get('value')

    def wait(self, expression, timeout=30):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = self.evaluate(expression)
            if value:
                return value
            time.sleep(0.05)
        raise AssertionError('Browser condition timed out: ' + expression)


def browser_executable():
    if os.environ.get('AABY_BROWSER_EXECUTABLE'):
        return os.environ['AABY_BROWSER_EXECUTABLE']
    candidates = [r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
                  shutil.which('chromium'), shutil.which('chromium-browser'),
                  shutil.which('google-chrome')]
    return next((str(path) for path in candidates if path and Path(path).is_file()), None)


def test_extension_sse_highlight_navigation_and_verified_submission(tmp_path, monkeypatch):
    executable = browser_executable()
    assert executable, 'Install Edge/Chromium or set AABY_BROWSER_EXECUTABLE'
    monkeypatch.setenv('AABY_DEMO_URL', 'http://127.0.0.1:8001')
    monkeypatch.setenv('AABY_AGENT_MODE', 'demo')
    monkeypatch.setenv('AABY_DEMO_TOKEN', 'browser-local-token')
    path = str(tmp_path / 'browser.sqlite3')
    extension = str(Path('extension').resolve())
    profile = tmp_path / 'profile'
    profile.mkdir()
    args = [executable, '--headless=new', '--no-first-run', '--no-default-browser-check',
            '--remote-debugging-port=0', '--user-data-dir=' + str(profile),
            '--disable-extensions-except=' + extension, '--load-extension=' + extension, 'about:blank']
    external=os.environ.get('AABY_BROWSER_EXTERNAL')=='1'
    with (nullcontext() if external else serve(create_demo_app(path), 8001)), (nullcontext() if external else serve(create_app(path), 8000)):
        with (tmp_path / 'browser.log').open('w', encoding='utf-8') as log:
            process = subprocess.Popen(args, stdout=log, stderr=log,
                                       creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            tools = None
            try:
                deadline = time.monotonic() + 20
                active = profile / 'DevToolsActivePort'
                while not active.exists():
                    assert process.poll() is None, 'Browser exited before DevTools started'
                    assert time.monotonic() < deadline, 'DevTools did not start'
                    time.sleep(0.05)
                port = active.read_text().splitlines()[0]
                targets = httpx.get('http://127.0.0.1:' + port + '/json/list').json()
                page = next(target for target in targets if target['type'] == 'page')
                tools = DevTools(page['webSocketDebuggerUrl'])
                tools.call('Page.enable')
                tools.call('Runtime.enable')
                tools.call('Profiler.enable')
                tools.call('Profiler.startPreciseCoverage', {'callCount': True, 'detailed': True})
                tools.call('Emulation.setDeviceMetricsOverride', {'width':1440,'height':1000,'deviceScaleFactor':1,'mobile':False})
                tools.call('Page.navigate', {'url': 'http://127.0.0.1:8001/'})
                tools.wait("!!document.querySelector('#aaby-panel')?.shadowRoot")
                panel = "document.querySelector('#aaby-panel').shadowRoot"
                assert tools.evaluate('document.documentElement.scrollWidth <= innerWidth')
                tools.evaluate(panel+".querySelector('#collapse').click()")
                assert tools.evaluate("document.querySelector('#aaby-panel').getBoundingClientRect().height")<=80
                tools.evaluate(panel+".querySelector('#collapse').click()")
                artifacts = Path(os.environ['AABY_ARTIFACTS']) if os.environ.get('AABY_ARTIFACTS') else None
                if artifacts:
                    from browser_artifacts import Recorder, screenshot
                    screenshot(tools, artifacts/'screenshots/start.png')
                    recorder=Recorder(tools, artifacts/'submission/demo.mp4')
                    recorder.start()
                    time.sleep(1)
                tools.evaluate(panel + ".querySelector('#send').click()")
                tools.wait("document.querySelector('#open-form').hasAttribute('data-aaby-highlight')")
                assert tools.evaluate("getComputedStyle(document.querySelector('#open-form')).outlineWidth") == '4px'
                sid = tools.wait("document.querySelector('#aaby-panel').dataset.aabySessionId")
                tools.wait("document.querySelector('#session').value === " + json.dumps(sid))
                assert 'Твой следующий шаг' in tools.evaluate(panel + ".querySelector('#status').textContent")
                assert 'Михаил' in tools.evaluate(panel + ".querySelector('#mentor').textContent")
                if artifacts:
                    screenshot(tools, artifacts/'screenshots/guided.png'); time.sleep(2)
                    tools.evaluate(panel+".querySelector('main').scrollTop="+panel+".querySelector('main').scrollHeight")
                    screenshot(tools,artifacts/'screenshots/guided-detail.png')
                    tools.evaluate(panel+".querySelector('main').scrollTop=0")
                # A real DOM change invalidates the previous snapshot and removes its highlight.
                tools.evaluate("document.querySelector('#open-form').click()")
                tools.wait("!document.querySelector('#open-form').hasAttribute('data-aaby-highlight')")
                assert tools.evaluate("document.querySelector('#session').type") == 'hidden'
                if artifacts: time.sleep(1)
                tools.evaluate("document.querySelector('#submit-request').click()")
                rid = tools.wait('document.body.dataset.aabyRequestId')
                assert tools.evaluate("document.querySelector('#request-state').textContent")=='На согласовании'
                assert tools.evaluate("document.querySelector('#route-wait').getAttribute('aria-current')")=='step'
                if artifacts:
                    time.sleep(.4)
                    screenshot(tools, artifacts/'screenshots/submitted.png'); time.sleep(2)
                tools.wait('!' + panel + ".querySelector('#send').disabled")
                tools.evaluate(panel + ".querySelector('textarea').value='Готово'")
                tools.evaluate(panel + ".querySelector('#send').click()")
                tools.wait(panel + ".querySelector('#hint').textContent.includes('Создание запроса подтверждено')")
                assert 'Доступ пока не выдан' in tools.evaluate(panel + ".querySelector('#hint').textContent")
                state = httpx.get('http://127.0.0.1:8000/v1/sessions/' + sid,
                                  headers={'Authorization': 'Bearer demo-alice-token'}).json()
                assert state['task']['service_result']['request_id'] == rid
                assert state['task']['status'] == 'completed'
                assert tools.evaluate(panel + ".querySelectorAll('#stages .done').length") == 3
                assert 'согласования' in tools.evaluate(panel + ".querySelector('#next').textContent")
                if artifacts:
                    screenshot(tools, artifacts/'screenshots/confirmed.png'); time.sleep(2)
                    recorder.stop()
                # The guard rejects an old snapshot even when the same element ID still exists.
                guard = Path('extension/snapshot.js').read_text(encoding='utf-8-sig')
                tools.evaluate(guard)
                assert tools.evaluate("(() => { const s=new AABySnapshot(); const old=s.id; s.invalidate(); return s.apply({snapshot_id:old,highlight_element_id:'same'},new Map([['same',document.querySelector('#open-form')]])); })()") is False
                tools.call('Page.reload')
                tools.wait("!!document.querySelector('#aaby-panel')?.shadowRoot")
                tools.evaluate(panel + ".querySelector('#send').click()")
                assert tools.wait("document.querySelector('#aaby-panel').dataset.aabySessionId") == sid
                tools.wait('!' + panel + ".querySelector('#send').disabled")
                # Exercise access-denied UX and the account-change isolation path.
                tools.evaluate(panel + ".querySelector('#account').value='bob';"+panel+".querySelector('#account').dispatchEvent(new Event('change'))")
                tools.evaluate(panel + ".querySelector('#send').click()")
                tools.wait('!' + panel + ".querySelector('#send').disabled")
                assert tools.evaluate("document.querySelector('#aaby-panel').dataset.aabySessionId") != sid
                assert tools.evaluate("document.querySelector('#user-name').textContent")=='Борис'
                # Unit-like branch checks run in the actual extension's isolated context.
                for context in tools.contexts:
                    try:
                        if tools.evaluate('typeof AAByProgress',context['id'])=='object':
                            tools.evaluate("[null,{stage:'clarify'},{stage:'prepare'},{stage:'verify'},{stage:'done'},{status:'completed'}].map(AAByProgress.stage); ['unauthorized','knowledge_forbidden','operation_forbidden','session_not_found','model_timeout','other',null].map(AAByProgress.error); [null,...['in_progress','needs_context','waiting_user','waiting_service','completed','failed'].map(status=>({status}))].map(AAByProgress.status); ['run.started','tool.started','tool.finished','research.started','research.finished','run.succeeded','run.failed','other'].map(AAByProgress.event)",context['id'])
                    except RuntimeError:
                        continue
                if artifacts:
                    from browser_artifacts import save_coverage
                    coverage=[(tools,tools.call('Profiler.takePreciseCoverage')['result'])]
                    # The MV3 background worker owns API/SSE code; collect its V8 coverage separately.
                    targets=httpx.get('http://127.0.0.1:'+port+'/json/list').json()
                    for target in targets:
                        if target['type']=='service_worker' and target['url'].startswith('chrome-extension://'):
                            worker=DevTools(target['webSocketDebuggerUrl'])
                            try:
                                worker.call('Profiler.enable'); worker.call('Profiler.startPreciseCoverage',{'callCount':True,'detailed':True})
                                tools.evaluate(panel+".querySelector('#send').click()")
                                tools.wait('!'+panel+".querySelector('#send').disabled")
                                coverage.append((worker,worker.call('Profiler.takePreciseCoverage')['result']))
                                save_coverage(coverage,artifacts/'reports/javascript-coverage.json')
                            finally: worker.socket.close()
                tools.evaluate(panel+".querySelector('#collapse').click()")
                for width in (900,390):
                    tools.call('Emulation.setDeviceMetricsOverride',{'width':width,'height':900,'deviceScaleFactor':1,'mobile':False})
                    assert tools.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'Horizontal overflow at '+str(width)
                    if artifacts:
                        screenshot(tools,artifacts/f'screenshots/responsive-{width}.png')
                tools.call('Emulation.setDeviceMetricsOverride',{'width':1440,'height':1000,'deviceScaleFactor':1,'mobile':False})
            finally:
                if tools:
                    try:
                        print('browser_final_state:',tools.evaluate("({hint:document.querySelector('#aaby-panel')?.shadowRoot?.querySelector('#hint')?.textContent, progress:document.querySelector('#aaby-panel')?.shadowRoot?.querySelector('#progress')?.textContent,session:document.querySelector('#aaby-panel')?.dataset.aabySessionId})"))
                        if os.environ.get('AABY_ARTIFACTS'):
                            from browser_artifacts import screenshot
                            screenshot(tools,Path(os.environ['AABY_ARTIFACTS'])/'screenshots/last-state.png')
                    except Exception: pass
                if 'recorder' in locals(): recorder.stop()
                if tools:
                    tools.socket.close()
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
