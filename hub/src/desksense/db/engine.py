"""SQLite engine with the settings every connection must have.

- WAL: readers (backup, sqlite3 CLI) never block the hub's writer.
- synchronous=NORMAL: in WAL mode a commit does not fsync, so writes from the event loop
  stay sub-millisecond on an SD card; at worst the last commits before a power cut are lost,
  the database itself stays consistent.
- foreign_keys=ON (off only while migrating, as Alembic batch mode recreates tables).
- Real BEGIN/COMMIT: pysqlite's legacy transaction handling never wraps DDL, so a migration
  that fails halfway would leave a half-migrated schema. We take over BEGIN ourselves so
  every migration is all-or-nothing (SQLite supports transactional DDL).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event


def sqlite_url(path: Path) -> str:
    return f"sqlite:///{path}"


def create_db_engine(path: Path, *, foreign_keys: bool = True) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(sqlite_url(path))

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn: Any, _record: Any) -> None:
        dbapi_conn.isolation_level = None  # we emit BEGIN ourselves (see "begin" below)
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA busy_timeout=5000")
        cur.execute(f"PRAGMA foreign_keys={'ON' if foreign_keys else 'OFF'}")
        cur.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn: Any) -> None:
        conn.exec_driver_sql("BEGIN")

    return engine
