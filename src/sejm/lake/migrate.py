"""Schema migrations for the DuckLake warehouse.

Migrations are plain SQL files in migrations/, named NNNN_description.sql and applied in
order of NNNN. Each one runs in its own transaction and is recorded in
meta.schema_migrations, so `upgrade` only applies what is missing. There is no downgrade:
undo a change with a new migration.

    python -m sejm.lake.migrate upgrade          # apply pending migrations
    python -m sejm.lake.migrate current          # last applied migration
    python -m sejm.lake.migrate history          # all migrations, applied or pending
    python -m sejm.lake.migrate new "add votes"  # new empty migration file (no database)
"""

import argparse
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from utils.db import connect_lake

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_FILE_RE = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


def _migrations() -> list[tuple[str, str, Path]]:
    found = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        match = _FILE_RE.match(path.name)
        if not match:
            raise SystemExit(
                f"unexpected file name in {MIGRATIONS_DIR}: {path.name}"
            )
        found.append((match[1], match[2], path))
    versions = [v for v, _, _ in found]
    if len(set(versions)) != len(versions):
        raise SystemExit(f"duplicate migration numbers in {MIGRATIONS_DIR}")
    return found


def _ensure_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("CREATE SCHEMA IF NOT EXISTS meta")
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS meta.schema_migrations (
            version VARCHAR NOT NULL,
            name VARCHAR NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL
        )
        """
    )


def _applied(con: duckdb.DuckDBPyConnection) -> dict[str, tuple[str, object]]:
    _ensure_table(con)
    rows = con.execute(
        "SELECT version, name, applied_at FROM meta.schema_migrations ORDER BY version"
    ).fetchall()
    return {version: (name, applied_at) for version, name, applied_at in rows}


def upgrade() -> None:
    con = connect_lake()
    applied = _applied(con)
    pending = [m for m in _migrations() if m[0] not in applied]
    if not pending:
        print("schema is up to date")
        return
    for version, name, path in pending:
        print(f"applying {path.name}")
        con.execute("BEGIN")
        try:
            con.execute(path.read_text())
            con.execute(
                "INSERT INTO meta.schema_migrations VALUES ($v, $n, now())",
                {"v": version, "n": name},
            )
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
    print(f"at {pending[-1][0]}_{pending[-1][1]}")


def current() -> None:
    applied = _applied(connect_lake())
    if not applied:
        print("no migrations applied")
        return
    version = max(applied)
    name, applied_at = applied[version]
    print(f"{version}_{name} (applied {applied_at})")


def history() -> None:
    applied = _applied(connect_lake())
    for version, name, _ in _migrations():
        state = (
            f"applied {applied[version][1]}"
            if version in applied
            else "pending"
        )
        print(f"{version}_{name}: {state}")


def new(message: str) -> None:
    slug = re.sub(r"[^a-z0-9]+", "_", message.lower()).strip("_")
    if not slug:
        raise SystemExit("message must contain letters or digits")
    existing = _migrations()
    version = f"{int(existing[-1][0]) + 1 if existing else 1:04d}"
    path = MIGRATIONS_DIR / f"{version}_{slug}.sql"
    path.write_text(
        f"-- {message}\n--\n-- Created {datetime.now(UTC).date().isoformat()}\n\n"
    )
    print(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m sejm.lake.migrate")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("upgrade")
    sub.add_parser("current")
    sub.add_parser("history")
    sub.add_parser("new").add_argument("message")
    args = parser.parse_args(argv)
    if args.command == "new":
        new(args.message)
    else:
        {"upgrade": upgrade, "current": current, "history": history}[
            args.command
        ]()


if __name__ == "__main__":
    sys.exit(main())
