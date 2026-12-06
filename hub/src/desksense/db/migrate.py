"""Schema migrations (Alembic) and online backups.

The hub calls `upgrade()` on start, so a deploy that ships a new migration applies it
automatically. Before touching an existing database that is behind, it takes a backup.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

from desksense.db.engine import create_db_engine

log = logging.getLogger(__name__)

SCRIPT_LOCATION = "desksense.db:migrations"


class MigrationError(RuntimeError):
    pass


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", SCRIPT_LOCATION)
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config()).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def upgrade(db_path: Path, revision: str = "head", *, backup_dir: Path | None = None) -> None:
    """Bring the database to `revision`, atomically. Backs up first if there is data to lose."""
    engine = create_db_engine(db_path, foreign_keys=False)  # batch mode recreates tables
    try:
        current, head = current_revision(engine), head_revision()
        if current == head and revision == "head":
            return
        if current is not None:
            backup(db_path, backup_dir or db_path.parent / "backups", prefix=f"pre-{head}")
        log.info("Migrating database %s: %s -> %s", db_path, current, revision)
        _run(engine, lambda cfg: command.upgrade(cfg, revision))
    finally:
        engine.dispose()


def downgrade(db_path: Path, revision: str) -> None:
    engine = create_db_engine(db_path, foreign_keys=False)
    try:
        _run(engine, lambda cfg: command.downgrade(cfg, revision))
    finally:
        engine.dispose()


def _run(engine: Engine, action: Callable[[Config], None]) -> None:
    cfg = alembic_config()
    with engine.begin() as conn:  # one transaction: all migrations apply, or none do
        cfg.attributes["connection"] = conn
        action(cfg)
        violations = conn.execute(text("PRAGMA foreign_key_check")).fetchall()
        if violations:
            raise MigrationError(f"Foreign key violations after migration: {violations[:5]}")


def backup(db_path: Path, dest_dir: Path, *, prefix: str = "desksense", keep: int = 14) -> Path:
    """Consistent online copy (SQLite backup API; safe while the hub is writing).

    Keeps the newest `keep` backups with the same prefix.
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = dest_dir / f"{prefix}-{stamp}.db"
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    try:
        with dst:
            src.backup(dst)
        result = dst.execute("PRAGMA quick_check").fetchone()
        if result is None or result[0] != "ok":
            raise MigrationError(f"Backup {dest} failed quick_check: {result}")
    finally:
        dst.close()
        src.close()
    for old in sorted(dest_dir.glob(f"{prefix}-*.db"))[:-keep]:
        old.unlink()
    log.info("Database backup written to %s", dest)
    return dest
