"""Additive schema migration for PostgreSQL and explicit SQLite test databases."""
from sqlalchemy import (MetaData, Table, Column, Integer, Text, ForeignKey, Index,
                        UniqueConstraint, CheckConstraint, text, inspect)

metadata = MetaData()
versions = Table("schema_versions", metadata, Column("version", Integer, primary_key=True))
sessions = Table("sessions", metadata, Column("id", Text, primary_key=True),
                 Column("owner_id", Text),
                 Column("status", Text, nullable=False, server_default="needs_context"))
hints = Table("hints", metadata, Column("seq", Integer, primary_key=True, autoincrement=True),
              Column("session_id", Text, ForeignKey("sessions.id"), nullable=False),
              Column("response", Text, nullable=False),
              Column("created_at", Text, nullable=False, server_default=text("CURRENT_TIMESTAMP")))
runs = Table("runs", metadata, Column("id", Text, primary_key=True),
             Column("session_id", Text, ForeignKey("sessions.id"), nullable=False),
             Column("request_id", Text, nullable=False), Column("fingerprint", Text, nullable=False),
             Column("snapshot_id", Text, nullable=False),
             Column("state", Text, nullable=False, server_default="pending"),
             Column("error", Text), Column("response", Text),
             UniqueConstraint("session_id", "request_id"))
Index("one_active_run", runs.c.session_id, unique=True,
      sqlite_where=runs.c.state == "pending", postgresql_where=runs.c.state == "pending")
messages = Table("messages", metadata,
                 Column("seq", Integer, primary_key=True, autoincrement=True),
                 Column("session_id", Text, ForeignKey("sessions.id"), nullable=False),
                 Column("role", Text, nullable=False), Column("text", Text, nullable=False),
                 Column("snapshot_id", Text, nullable=False),
                 Column("run_id", Text, ForeignKey("runs.id")),
                 Column("hint_seq", Integer, ForeignKey("hints.seq"), unique=True),
                 Column("created_at", Text, nullable=False, server_default=text("CURRENT_TIMESTAMP")),
                 CheckConstraint("role IN ('user', 'assistant')"))
Index("messages_session", messages.c.session_id, messages.c.seq)
Index("one_run_message_per_role", messages.c.run_id, messages.c.role, unique=True,
      sqlite_where=messages.c.run_id.is_not(None), postgresql_where=messages.c.run_id.is_not(None))
tasks = Table("tasks", metadata, Column("session_id", Text, ForeignKey("sessions.id"), primary_key=True),
              Column("state", Text, nullable=False))
events = Table("events", metadata, Column("seq", Integer, primary_key=True, autoincrement=True),
               Column("run_id", Text, ForeignKey("runs.id"), nullable=False),
               Column("kind", Text, nullable=False), Column("data", Text, nullable=False))
Index("events_run", events.c.run_id, events.c.seq)
access_requests = Table("demo_access_requests", metadata,
                        Column("id", Text, primary_key=True),
                        Column("session_id", Text, ForeignKey("sessions.id"), nullable=False),
                        Column("resource", Text, nullable=False), Column("role", Text, nullable=False),
                        Column("status", Text, nullable=False, server_default="submitted"))


def migrate(engine):
    with engine.begin() as db:
        if engine.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(618831004)"))
        metadata.create_all(db)
        if "owner_id" not in {c["name"] for c in inspect(db).get_columns("sessions")}:
            # Unowned legacy data stays private until explicitly assigned by an administrator.
            db.execute(text("ALTER TABLE sessions ADD COLUMN owner_id TEXT"))
        if db.execute(versions.select()).first() is None:
            db.execute(versions.insert().values(version=1))
        if db.execute(versions.select().where(versions.c.version == 2)).first() is None:
            db.execute(versions.insert().values(version=2))
