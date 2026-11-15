"""Conservative persistent budget for the explicitly approved verification model.

Single-process worker only; share the ledger between CLI and API, never run both concurrently.
"""
import hashlib
import json as jsonlib
import os
from decimal import Decimal
from pathlib import Path
from aaby.privacy import redact

MODEL = 'google/gemini-3.1-flash-lite'
CEILING = Decimal('0.49')
# At price caps below: <= 1,048,576 input tokens + 1,200 output tokens = $0.263944.
# Reserve $0.27 per attempt, including failed/unknown-cost requests; never retry automatically.
RESERVE = Decimal('0.27')


class BudgetClient:
    def __init__(self, client, key, ledger_path, ceiling=CEILING):
        self.client, self.key, self.path = client, key, ledger_path
        self.ceiling = min(CEILING, Decimal(str(ceiling)))
        if self.ceiling <= 0:
            raise ValueError('Budget must be positive')
        self.fingerprint = hashlib.sha256(key.encode()).hexdigest()[:16]
        self.state = jsonlib.loads(self.path.read_text()) if self.path.exists() else {
            'key_fingerprint': self.fingerprint, 'baseline_usage': None, 'charged': '0', 'requests': [],
        }
        if self.state['key_fingerprint'] != self.fingerprint:
            raise RuntimeError('Budget ledger belongs to a different key')

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(jsonlib.dumps(self.state, indent=2), encoding='utf-8')
        temp.replace(self.path)

    async def usage(self):
        response = await self.client.get('https://openrouter.ai/api/v1/key', headers={'Authorization': 'Bearer '+self.key})
        if response.status_code != 200:
            raise RuntimeError('Cannot verify remaining budget; stopping')
        return response.json()['data']

    async def post(self, url, *, headers, json: dict, timeout):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        lock=self.path.with_suffix('.lock')
        try:
            descriptor=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError as error:
            raise RuntimeError('Budget ledger is busy; no request sent') from error
        os.close(descriptor)
        try:
            if self.path.exists():
                self.state=jsonlib.loads(self.path.read_text())
                if self.state['key_fingerprint']!=self.fingerprint:
                    raise RuntimeError('Budget ledger belongs to a different key')
            return await self._post_locked(url,headers=headers,json=json,timeout=timeout)
        finally:
            lock.unlink()

    async def _post_locked(self, url, *, headers, json: dict, timeout):
        data = await self.usage()
        usage = Decimal(str(data['usage']))
        if self.state['baseline_usage'] is None:
            self.state['baseline_usage'] = str(usage)
        spent = max(Decimal(self.state['charged']), usage - Decimal(self.state['baseline_usage']))
        remaining = data.get('limit_remaining')
        if spent + RESERVE > self.ceiling or (remaining is not None and Decimal(str(remaining)) < RESERVE):
            raise RuntimeError('Budget ceiling reached; no request sent')
        if json['model'] != MODEL or json['max_tokens'] > 1200:
            raise RuntimeError('Unapproved model or token bound')
        json['provider'].update(max_price={'prompt': 0.25, 'completion': 1.5, 'request': 0}, allow_fallbacks=False)
        json['reasoning'] = {'enabled': False}
        # Persist the worst-case charge BEFORE the network request, including a crash/timeout.
        self.state['charged'] = str(Decimal(self.state['charged']) + RESERVE)
        attempt = {'cost_usd': str(RESERVE), 'accounted_as': 'worst_case_reserve'}
        self.state['requests'].append(attempt)
        self.save()
        response = await self.client.post(url, headers=headers, json=json, timeout=timeout)
        attempt['http_status'] = response.status_code
        if response.status_code != 200:
            try:
                attempt['provider_error'] = redact(str(response.json().get('error', {}).get('message', 'request_rejected')))[:400]
            except ValueError:
                attempt['provider_error'] = 'request_rejected'
            self.save()
        try:
            envelope = response.json()
            if response.status_code in (400,401,402,404,422) and not envelope.get('id'):
                # Rejected before generation, with no generation identifier or usage.
                self.state['charged'] = str(Decimal(self.state['charged']) - RESERVE)
                attempt.update(cost_usd='0',accounted_as='rejected_before_generation')
                self.save()
            cost = envelope.get('usage', {}).get('cost')
            if cost is not None:
                cost = Decimal(str(cost))
                if cost < 0 or cost > RESERVE:
                    raise RuntimeError('Unexpected charge; stopping')
                self.state['charged'] = str(Decimal(self.state['charged']) - RESERVE + cost)
                attempt.update(cost_usd=str(cost), accounted_as='provider_usage', http_status=response.status_code)
                self.save()
        except (ValueError, TypeError):
            pass  # Keep full reserve if response cost cannot be read.
        return response

