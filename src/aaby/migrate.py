import argparse

from sqlalchemy import select, text

from aaby.privacy import redact
from aaby.schema import metadata
from aaby.store import Store


def copy_database(source: str, target: str, legacy_owner: str | None = None):
    """Copy into an empty target in one transaction. Source data is retained."""
    old, new = Store(source), Store(target)
    try:
        tables = [table for table in metadata.sorted_tables if table.name != "schema_versions"]
        with old.connect() as src, new.connect() as dest:
            if any(dest.execute(select(table).limit(1)).first() for table in tables):
                raise ValueError("Target database must be empty")
            for table in tables:
                rows = [dict(row) for row in src.execute(select(table)).mappings()]
                # Clean legacy payloads as well as new transcripts during migration.
                fields = {"hints": ["response"], "messages": ["text"], "runs": ["response"],
                          "tasks": ["state"], "events": ["data"]}.get(table.name, [])
                for row in rows:
                    if table.name == "sessions" and row["owner_id"] is None and legacy_owner:
                        row["owner_id"] = legacy_owner
                    for field in fields:
                        if row[field] is not None:
                            row[field] = redact(row[field])
                if rows:
                    dest.execute(table.insert(), rows)
                if new.engine.dialect.name == "postgresql" and "seq" in table.c:
                    # Table identifiers come exclusively from our schema metadata.
                    dest.execute(text(f"SELECT setval(pg_get_serial_sequence('{table.name}', 'seq'), "
                                      f"COALESCE((SELECT MAX(seq) FROM {table.name}), 1), "
                                      f"EXISTS (SELECT 1 FROM {table.name}))"))
    finally:
        old.close()
        new.close()


def main():  # pragma: no cover
    parser = argparse.ArgumentParser(description="Copy AABy history to an empty database")
    parser.add_argument("--source", required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--legacy-owner", choices=["demo-alice", "demo-bob"],
                        help="Explicitly assign previously unowned sessions in the target copy")
    args = parser.parse_args()
    copy_database(args.source, args.target, args.legacy_owner)
