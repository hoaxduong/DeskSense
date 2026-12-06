"""Alembic environment.

Two ways in:
- the hub (desksense.db.migrate) passes an open connection in config.attributes;
- the alembic CLI: we open the database from -x db=... or the hub Settings.
"""

from __future__ import annotations

from pathlib import Path

from alembic import context
from sqlalchemy import Connection

from desksense.config import Settings
from desksense.db.engine import create_db_engine
from desksense.db.schema import metadata

config = context.config


def _configure(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=metadata,
        render_as_batch=True,  # SQLite cannot ALTER most things: recreate-and-copy instead
        transactional_ddl=True,  # real with our BEGIN handling (desksense.db.engine)
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _db_path() -> Path:
    override = context.get_x_argument(as_dictionary=True).get("db")
    if override:
        return Path(override)
    path = Settings().db_path
    if path is None:
        raise SystemExit("DESKSENSE_DB_PATH is empty; pass -x db=path/to.db")
    return path


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) mode is not supported: migrate a database file instead")

shared: Connection | None = config.attributes.get("connection")
if shared is not None:
    _configure(shared)
else:
    engine = create_db_engine(_db_path(), foreign_keys=False)
    with engine.connect() as conn:
        _configure(conn)
    engine.dispose()
