import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from sqlalchemy import create_engine, event, select, text, update

from aaby.contracts import Hint
from aaby.privacy import redact, redact_data
from aaby.schema import events, hints, messages, migrate, runs, sessions, tasks

DEFAULT_DATABASE_URL = "postgresql+pg8000://aaby@127.0.0.1:5432/aaby"


class RunConflict(Exception):
    pass


def encode(value):
    return json.dumps(redact_data(value), ensure_ascii=False)


class Store:
    def __init__(self, path: str):
        self.path = path
        if "://" not in path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            path = "sqlite:///" + Path(path).resolve().as_posix()
        if path.startswith("postgresql://"):
            path = path.replace("postgresql://", "postgresql+pg8000://", 1)
        self.engine = create_engine(path, pool_pre_ping=True)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def configure(db, _):
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA busy_timeout=10000")
        migrate(self.engine)
        with self.connect() as db:
            if self.engine.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(618831004)"))
            else:
                db.exec_driver_sql("BEGIN IMMEDIATE")
            legacy = db.execute(select(hints).outerjoin(messages, messages.c.hint_seq == hints.c.seq)
                                .where(messages.c.seq.is_(None)).order_by(hints.c.seq)).mappings().all()
            for row in legacy:
                hint = Hint.model_validate_json(row["response"])
                db.execute(messages.insert().values(
                    session_id=row["session_id"], role="assistant", text=redact(hint.text),
                    snapshot_id=hint.snapshot_id, hint_seq=row["seq"], created_at=row["created_at"]))

    @contextmanager
    def connect(self):
        with self.engine.begin() as db:
            yield db

    def _lock(self, db, session_id):
        if self.engine.dialect.name == "sqlite":
            db.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            db.execute(select(sessions.c.id).where(sessions.c.id == session_id).with_for_update())

    def create_session(self, owner_id="demo-alice"):
        sid = str(uuid4())
        with self.connect() as db:
            db.execute(sessions.insert().values(id=sid, owner_id=owner_id))
        return sid

    def owns_session(self, session_id, owner_id):
        with self.connect() as db:
            return db.execute(select(sessions.c.id).where(
                sessions.c.id == session_id, sessions.c.owner_id == owner_id)).first() is not None

    def get_session(self, session_id):
        with self.connect() as db:
            status = db.execute(select(sessions.c.status).where(sessions.c.id == session_id)).scalar_one_or_none()
            if status is None:
                return None
            responses = db.execute(select(hints.c.response).where(hints.c.session_id == session_id)
                                   .order_by(hints.c.seq)).scalars().all()
            task = db.execute(select(tasks.c.state).where(tasks.c.session_id == session_id)).scalar_one_or_none()
        return {"id": session_id, "status": status, "hints": [json.loads(h) for h in responses],
                "messages": self.get_messages(session_id), "task": json.loads(task) if task else None}

    def save_exchange(self, session_id, turn, hint):
        with self.connect() as db:
            self._lock(db, session_id)
            if db.execute(select(runs.c.id).where(runs.c.session_id == session_id, runs.c.state == "pending")).first():
                raise RunConflict("session_busy")
            self._user_message(db, session_id, turn)
            self._assistant_message(db, session_id, hint)

    @staticmethod
    def _user_message(db, session_id, turn, run_id=None):
        db.execute(messages.insert().values(session_id=session_id, role="user", text=redact(turn.message),
                                           snapshot_id=turn.page.snapshot_id, run_id=run_id))

    @staticmethod
    def _assistant_message(db, session_id, hint, run_id=None):
        hint = Hint.model_validate(redact_data(hint.model_dump()))
        seq = db.execute(hints.insert().values(session_id=session_id, response=hint.model_dump_json())
                         .returning(hints.c.seq)).scalar_one()
        db.execute(messages.insert().values(session_id=session_id, role="assistant", text=hint.text,
                                           snapshot_id=hint.snapshot_id, run_id=run_id, hint_seq=seq))
        db.execute(update(sessions).where(sessions.c.id == session_id).values(status=hint.status))

    def get_messages(self, session_id, before_run_id=None):
        query = select(messages.c.seq, messages.c.role, messages.c.text, messages.c.snapshot_id,
                       messages.c.run_id, messages.c.created_at, runs.c.state.label("run_state"), runs.c.error
                       ).outerjoin(runs, runs.c.id == messages.c.run_id).where(messages.c.session_id == session_id)
        if before_run_id:
            anchor = select(messages.c.seq).where(messages.c.session_id == session_id,
                                                 messages.c.run_id == before_run_id, messages.c.role == "user")
            query = query.where(messages.c.seq < anchor.scalar_subquery())
        with self.connect() as db:
            return [dict(row) for row in db.execute(query.order_by(messages.c.seq)).mappings()]

    def create_run(self, session_id, request):
        fingerprint = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
        with self.connect() as db:
            self._lock(db, session_id)
            row = db.execute(select(runs.c.id, runs.c.fingerprint).where(
                runs.c.session_id == session_id, runs.c.request_id == request.request_id)).first()
            if row:
                if row.fingerprint != fingerprint:
                    raise RunConflict("idempotency_conflict")
                rid, created = row.id, False
            else:
                if db.execute(select(runs.c.id).where(runs.c.session_id == session_id, runs.c.state == "pending")).first():
                    raise RunConflict("session_busy")
                rid, created = str(uuid4()), True
                db.execute(runs.insert().values(id=rid, session_id=session_id, request_id=request.request_id,
                                               fingerprint=fingerprint, snapshot_id=request.page.snapshot_id))
                self._user_message(db, session_id, request, rid)
                self._event(db, rid, "run.started", {"snapshot_id": request.page.snapshot_id})
        return self.get_run(session_id, rid), created

    def get_run(self, session_id, run_id):
        with self.connect() as db:
            row = db.execute(select(runs.c.id, runs.c.snapshot_id, runs.c.state, runs.c.error, runs.c.response)
                             .where(runs.c.session_id == session_id, runs.c.id == run_id)).mappings().first()
        if row is None:
            return None
        return {**row, "response": json.loads(row["response"]) if row["response"] else None}

    @staticmethod
    def _event(db, run_id, kind, data):
        db.execute(events.insert().values(run_id=run_id, kind=kind, data=encode(data)))

    def record_event(self, session_id, run_id, kind, data):
        with self.connect() as db:
            self._lock(db, session_id)
            if not db.execute(select(runs.c.id).where(runs.c.id == run_id, runs.c.session_id == session_id,
                                                     runs.c.state == "pending")).first():
                return
            self._event(db, run_id, kind, data)
            if kind == "task.updated":
                existing = db.execute(select(tasks.c.session_id).where(tasks.c.session_id == session_id)).first()
                if existing:
                    db.execute(update(tasks).where(tasks.c.session_id == session_id).values(state=encode(data)))
                else:
                    db.execute(tasks.insert().values(session_id=session_id, state=encode(data)))

    def get_events(self, session_id, run_id, after=0):
        with self.connect() as db:
            query = select(events).join(runs, runs.c.id == events.c.run_id).where(
                runs.c.session_id == session_id, events.c.run_id == run_id, events.c.seq > after).order_by(events.c.seq)
            return [{"id": row.seq, "event": row.kind, "data": json.loads(row.data)} for row in db.execute(query)]

    def finish_run(self, session_id, run_id, hint, error):
        if hint:
            hint = Hint.model_validate(redact_data(hint.model_dump()))
        with self.connect() as db:
            self._lock(db, session_id)
            updated = db.execute(update(runs).where(runs.c.id == run_id, runs.c.session_id == session_id,
                                                   runs.c.state == "pending").values(
                state="succeeded" if hint else "failed", error=error,
                response=hint.model_dump_json() if hint else None))
            if updated.rowcount:
                if hint:
                    self._assistant_message(db, session_id, hint, run_id)
                    self._event(db, run_id, "hint", hint.model_dump())
                else:
                    self._fail_task(db, session_id, run_id, error)
                self._event(db, run_id, "run.succeeded" if hint else "run.failed", {"error": error})

    def _fail_task(self, db, session_id, run_id, error):
        saved = db.execute(select(tasks.c.state).where(tasks.c.session_id == session_id)).scalar_one_or_none()
        if saved:
            state = json.loads(saved)
            state.update(status="failed", error=error)
            db.execute(update(tasks).where(tasks.c.session_id == session_id).values(state=encode(state)))
            self._event(db, run_id, "task.updated", state)

    def interrupt_pending_runs(self):
        # One server process; a distributed runtime needs explicit worker ownership.
        with self.connect() as db:
            pending = db.execute(select(runs.c.id, runs.c.session_id).where(runs.c.state == "pending")).all()
            db.execute(update(runs).where(runs.c.state == "pending").values(state="failed", error="run_interrupted"))
            for rid, sid in pending:
                self._fail_task(db, sid, rid, "run_interrupted")
                self._event(db, rid, "run.failed", {"error": "run_interrupted"})

    def close(self):
        self.engine.dispose()
