import asyncio
import json
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from aaby.agent import DemoAgent
from aaby.auth import accounts_from_env, identity_dependency
from aaby.contracts import RunRequest, Turn
from aaby.errors import AgentError
from aaby.openrouter import OpenRouterConfig
from aaby.runtime import AgentRuntime
from aaby.store import DEFAULT_DATABASE_URL, RunConflict, Store
from aaby.profiles import profile_for


class PayloadLimit:
    """Bound actual received bytes, including chunked requests with no Content-Length."""
    def __init__(self, app, limit=8_000_000):
        self.app, self.limit = app, limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        chunks, size = [], 0
        while True:
            part = await receive()
            if part["type"] == "http.disconnect":
                return
            size += len(part.get("body", b""))
            if size > self.limit:
                return await JSONResponse({"error": "payload_too_large"}, status_code=413)(scope, receive, send)
            chunks.append(part)
            if not part.get("more_body", False):
                break
        async def replay():
            if chunks:
                return chunks.pop(0)
            return await receive()
        await self.app(scope, replay, send)


def create_app(db_path: str | None = None, runtime=None) -> FastAPI:
    mode = os.environ.get("AABY_AGENT_MODE", "demo")
    if mode not in ("demo", "openrouter"):
        raise ValueError("Unsupported AABY_AGENT_MODE")
    store = Store(db_path or os.environ.get("AABY_DATABASE_URL") or os.environ.get("AABY_DB") or DEFAULT_DATABASE_URL)
    owned_runtime = runtime is None
    runtime = runtime or AgentRuntime(OpenRouterConfig.from_env() if mode == "openrouter" else None)
    store.interrupt_pending_runs()

    @asynccontextmanager
    async def lifespan(app):
        yield
        if owned_runtime:
            await run_in_threadpool(runtime.close)
        store.close()

    app = FastAPI(title="AABy", lifespan=lifespan)
    app.add_middleware(PayloadLimit)
    app.state.store, app.state.runtime = store, runtime
    current_identity = identity_dependency(accounts_from_env())

    def session_identity(session_id: str, identity=Depends(current_identity)):
        if not store.owns_session(session_id, identity.id):
            raise HTTPException(status_code=404, detail="session_not_found")
        return identity

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        return JSONResponse({"error": error.detail}, status_code=error.status_code, headers=error.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return JSONResponse({"error": "invalid_turn"}, status_code=422)

    @app.exception_handler(RunConflict)
    async def conflict(request, error):
        return JSONResponse({"error": str(error)}, status_code=409)

    @app.get("/health")
    def health():
        return {"status": "ok", "mode": mode}

    @app.post("/v1/sessions", status_code=201)
    def create_session(identity=Depends(current_identity)):
        return {"id": store.create_session(identity.id)}

    @app.get("/v1/me")
    def me(identity=Depends(current_identity)):
        return {"user_id": identity.id, "profile": profile_for(identity.id)}

    @app.get("/v1/sessions/{session_id}")
    def get_session(session_id: str, identity=Depends(session_identity)):
        return store.get_session(session_id) or JSONResponse({"error": "session_not_found"}, status_code=404)

    async def parse(request, schema):
        try:
            value = await request.json()
        except (ValueError, UnicodeError):
            return JSONResponse({"error": "invalid_json"}, status_code=400)
        try:
            return schema.model_validate(value)
        except ValidationError:
            return JSONResponse({"error": "invalid_turn"}, status_code=422)

    @app.post("/v1/sessions/{session_id}/turns")
    async def create_turn(session_id: str, request: Request, identity=Depends(session_identity)):
        if mode != "demo":
            return JSONResponse({"error": "async_runs_required"}, status_code=409)
        if await run_in_threadpool(store.get_session, session_id) is None:
            return JSONResponse({"error": "session_not_found"}, status_code=404)
        turn = await parse(request, Turn)
        if isinstance(turn, JSONResponse):
            return turn
        hint = DemoAgent().respond(turn)
        if not set(hint.source_ids) <= identity.instruction_ids:
            return JSONResponse({"error": "knowledge_forbidden"}, status_code=403)
        await run_in_threadpool(store.save_exchange, session_id, turn, hint)
        return hint.model_dump()

    @app.post("/v1/sessions/{session_id}/runs", status_code=202)
    async def create_run(session_id: str, request: Request, identity=Depends(session_identity)):
        session = await run_in_threadpool(store.get_session, session_id)
        if session is None:
            return JSONResponse({"error": "session_not_found"}, status_code=404)
        turn = await parse(request, RunRequest)
        if isinstance(turn, JSONResponse):
            return turn
        run, created = await run_in_threadpool(store.create_run, session_id, turn)
        if created:
            rid = run["id"]
            def finished(future):
                try:
                    hint = future.result()
                except AgentError as error:
                    store.finish_run(session_id, rid, None, error.code)
                except Exception:
                    store.finish_run(session_id, rid, None, "agent_failed")
                else:
                    store.finish_run(session_id, rid, hint, None)
            history = await run_in_threadpool(store.get_messages, session_id, rid)
            try:
                future = runtime.submit(turn, history, session_id=session_id, task=session["task"],
                                        profile=profile_for(identity.id),
                                        allowed_instruction_ids=identity.instruction_ids,
                                        on_event=lambda kind, data: store.record_event(session_id, rid, kind, data))
            except AgentError as error:
                await run_in_threadpool(store.finish_run, session_id, rid, None, error.code)
            else:
                future.add_done_callback(finished)
        return await run_in_threadpool(store.get_run, session_id, run["id"])

    @app.get("/v1/sessions/{session_id}/runs/{run_id}")
    def get_run(session_id: str, run_id: str, identity=Depends(session_identity)):
        return store.get_run(session_id, run_id) or JSONResponse({"error": "run_not_found"}, status_code=404)

    @app.get("/v1/sessions/{session_id}/runs/{run_id}/events")
    async def stream(session_id: str, run_id: str, request: Request, after: int = 0,
                     identity=Depends(session_identity)):
        if await run_in_threadpool(store.get_run, session_id, run_id) is None:
            return JSONResponse({"error": "run_not_found"}, status_code=404)
        try:
            cursor = max(after, int(request.headers.get("last-event-id", "0")), 0)
        except ValueError:
            return JSONResponse({"error": "invalid_event_id"}, status_code=400)
        async def events():
            nonlocal cursor
            idle = 0
            while not await request.is_disconnected():
                batch = await run_in_threadpool(store.get_events, session_id, run_id, cursor)
                for event in batch:
                    cursor = event["id"]
                    yield f"id: {cursor}\nevent: {event['event']}\ndata: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
                    if event["event"] in ("run.succeeded", "run.failed"):
                        return
                state = await run_in_threadpool(store.get_run, session_id, run_id)
                # Terminal event and state are committed together. Query again if it raced with this batch.
                if not batch and state["state"] != "pending":
                    tail = await run_in_threadpool(store.get_events, session_id, run_id, cursor)
                    if not tail:
                        return
                    continue
                idle += 1
                if idle % 50 == 0:
                    yield ": keep-alive\n\n"
                await asyncio.sleep(0.1)
        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def main():  # pragma: no cover
    import uvicorn
    uvicorn.run(create_app(), host="127.0.0.1", port=8000, workers=1)
