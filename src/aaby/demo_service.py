"""Local synthetic service: the user submits a form; MCP can only verify it."""
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from aaby.schema import access_requests, sessions
from aaby.store import DEFAULT_DATABASE_URL, Store
from aaby.auth import accounts_from_env, identity_dependency


class AccessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=100)
    resource: str = Field(pattern=r"^repo-alpha$")
    role: str = Field(pattern=r"^reader$")


def create_demo_app(db_path=None):
    store = Store(db_path or os.environ.get("AABY_DATABASE_URL") or DEFAULT_DATABASE_URL)

    @asynccontextmanager
    async def lifespan(app):
        yield
        store.close()

    app = FastAPI(title="AABy synthetic access service", lifespan=lifespan)
    app.state.store = store
    current_identity = identity_dependency(accounts_from_env())

    @app.get("/", response_class=HTMLResponse)
    def page():
        return Path(__file__).with_name("demo.html").read_text(encoding="utf-8")

    @app.post("/requests", status_code=201)
    def submit(body: AccessRequest, identity=Depends(current_identity)):
        if not store.owns_session(body.session_id, identity.id):
            return JSONResponse({"error": "session_not_found"}, status_code=404)
        if "demo-access-v1" not in identity.instruction_ids:
            return JSONResponse({"error": "operation_forbidden"}, status_code=403)
        with store.connect() as db:
            if not db.execute(select(sessions.c.id).where(sessions.c.id == body.session_id)).first():
                return JSONResponse({"error": "session_not_found"}, status_code=404)
            rid = str(uuid4())
            db.execute(access_requests.insert().values(id=rid, **body.model_dump()))
        return {"request_id": rid, **body.model_dump(), "status": "submitted"}

    @app.get("/requests/{request_id}")
    def status(request_id: str, session_id: str, authorization: str = Header(default="")):
        token = os.environ.get("AABY_DEMO_TOKEN", "local-demo-only")
        if not secrets.compare_digest(authorization, "Bearer " + token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        with store.connect() as db:
            row = db.execute(select(access_requests).where(access_requests.c.id == request_id,
                             access_requests.c.session_id == session_id)).mappings().first()
        if row is None:
            return JSONResponse({"error": "request_not_found"}, status_code=404)
        return {"request_id": row["id"], **{key: row[key] for key in ("session_id", "resource", "role", "status")}}

    return app


def main():  # pragma: no cover
    import uvicorn
    uvicorn.run(create_demo_app(), host="127.0.0.1", port=8001)
