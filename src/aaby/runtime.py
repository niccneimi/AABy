import asyncio
import queue
import threading
import os
from pathlib import Path
from concurrent.futures import Future

import httpx

from aaby.errors import AgentError
from aaby.mcp_client import connect_knowledge, connect_service
from aaby.openrouter import OpenRouterAgent
from aaby.orchestration import DemoWorkflow
from aaby.budget import BudgetClient


class AgentRuntime:
    """One bounded worker. All MCP contexts enter and exit in the worker task."""

    def __init__(self, config=None, capacity=8, connector=connect_knowledge, service_connector=connect_service):
        self.config, self.connector, self.service_connector = config, connector, service_connector
        self.jobs = queue.Queue(maxsize=capacity)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.thread = None

    def submit(self, turn, history, **context) -> Future:
        with self.lock:
            if self.stopping.is_set():
                raise AgentError("runtime_unavailable")
            future = Future()
            try:
                self.jobs.put_nowait((future, turn, history, context))
            except queue.Full as error:
                raise AgentError("queue_full") from error
            # Enqueue before starting so a failed connector cannot miss this future.
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name="aaby-agent", daemon=True)
                self.thread.start()
            return future

    def _fail_queued(self, code):
        while True:
            try:
                future, _, _, _ = self.jobs.get_nowait()
            except queue.Empty:
                break
            if not future.done():
                future.set_exception(AgentError(code))

    def _run(self):
        try:
            asyncio.run(self._serve())
        except Exception:
            with self.lock:
                self.stopping.set()
                self._fail_queued("knowledge_unavailable")
        finally:
            self._fail_queued("runtime_unavailable")

    async def _serve(self):
        async with self.connector() as knowledge, self.service_connector() as service:
            async with httpx.AsyncClient() as client:
                guarded = (BudgetClient(client, self.config.api_key,
                                        Path(os.environ.get('AABY_BUDGET_LEDGER','data/live-budget.json')),
                                        os.environ['AABY_SPEND_LIMIT_USD'])
                           if self.config and os.environ.get('AABY_SPEND_LIMIT_USD') else client)
                agent = (OpenRouterAgent(self.config, guarded, knowledge, service) if self.config
                         else DemoWorkflow(knowledge, service))
                while not self.stopping.is_set():
                    try:
                        future, turn, history, context = self.jobs.get_nowait()
                    except queue.Empty:
                        await asyncio.sleep(0.05)
                        continue
                    if not future.set_running_or_notify_cancel():
                        continue
                    try:
                        hint = await asyncio.wait_for(agent.respond(turn, history, **context), timeout=90)
                    except TimeoutError:
                        future.set_exception(AgentError("agent_timeout"))
                    except AgentError as error:
                        future.set_exception(error)
                    except Exception:
                        future.set_exception(AgentError("agent_failed"))
                    else:
                        future.set_result(hint)

    def close(self):
        with self.lock:
            self.stopping.set()
        if self.thread is not None:
            self.thread.join(timeout=5)
