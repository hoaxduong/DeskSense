"""Database admin CLI: `desksense-db` (or `python -m desksense.db`).

    desksense-db status               current vs head revision, row counts
    desksense-db upgrade [REV]        migrate (the hub also does this on start)
    desksense-db downgrade REV        roll back (take a backup first!)
    desksense-db history              list migrations
    desksense-db backup [--dest DIR] [--keep N]

The database is DESKSENSE_DB_PATH (from the environment / .env) unless --db is given.
On the Pi:
    sudo -u desksense /opt/desksense/hub/.venv/bin/desksense-db \
        --db /var/lib/desksense/desksense.db status
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from alembic import command

from desksense.config import Settings
from desksense.db import migrate
from desksense.db.engine import create_db_engine
from desksense.db.store import Store


def _db_path(arg: str | None) -> Path:
    if arg:
        return Path(arg)
    path = Settings().db_path
    if path is None:
        sys.exit("No database: set DESKSENSE_DB_PATH or pass --db")
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="desksense-db", description=__doc__.splitlines()[0])
    parser.add_argument("--db", help="SQLite file (default: DESKSENSE_DB_PATH)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="revision and row counts")
    up = sub.add_parser("upgrade", help="migrate forward")
    up.add_argument("revision", nargs="?", default="head")
    down = sub.add_parser("downgrade", help="migrate backward")
    down.add_argument("revision")
    sub.add_parser("history", help="list migrations")
    bk = sub.add_parser("backup", help="online backup")
    bk.add_argument("--dest", help="directory (default: <db dir>/backups)")
    bk.add_argument("--keep", type=int, default=14, help="backups to keep (default 14)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if args.cmd == "history":
        command.history(migrate.alembic_config())
        return

    path = _db_path(args.db)
    if args.cmd == "upgrade":
        migrate.upgrade(path, args.revision)
    elif args.cmd == "downgrade":
        migrate.downgrade(path, args.revision)
    elif args.cmd == "backup":
        if not path.exists():
            sys.exit(f"{path} does not exist")
        dest = Path(args.dest) if args.dest else path.parent / "backups"
        print(migrate.backup(path, dest, keep=args.keep))
    elif args.cmd == "status":
        logging.getLogger("alembic").setLevel(logging.WARNING)
        engine = create_db_engine(path)
        current, head = migrate.current_revision(engine), migrate.head_revision()
        print(f"database : {path}")
        verdict = "OK" if current == head else "BEHIND"
        print(f"revision : {current or '(empty)'}  head: {head}  {verdict}")
        if current is not None:
            for table, n in Store(engine).counts().items():
                print(f"  {table:<13} {n:>8}")
        engine.dispose()


if __name__ == "__main__":
    main()
