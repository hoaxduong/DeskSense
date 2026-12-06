from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from desksense.db import migrate
from desksense.db.__main__ import main
from desksense.db.engine import create_db_engine
from desksense.db.schema import metadata
from desksense.db.store import Store, from_ms, to_ms
from desksense.domain.models import Presence, Priority, Reminder, ReminderKind
from desksense.engine.arbiter import ReminderRecord, ReminderStatus
from desksense.sensors.aggregator import DeviceInfo, TelemetrySample

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
TABLES = {"devices", "telemetry", "reminders", "presence_log", "hub_state"}


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "desksense.db"


@pytest.fixture
def store(db: Path) -> Store:
    s = Store.open(db)
    yield s  # type: ignore[misc]
    s.close()


def _tables(db: Path) -> set[str]:
    engine = create_db_engine(db)
    names = set(inspect(engine).get_table_names()) - {"alembic_version"}
    engine.dispose()
    return names


def test_migrations_upgrade_downgrade_upgrade(db: Path) -> None:
    migrate.upgrade(db)
    assert _tables(db) == TABLES
    migrate.downgrade(db, "base")
    assert _tables(db) == set()
    migrate.upgrade(db)
    engine = create_db_engine(db)
    assert migrate.current_revision(engine) == migrate.head_revision()
    engine.dispose()


def test_schema_and_migrations_do_not_drift(db: Path) -> None:
    """Fails when schema.py changes without a migration (`make db-revision m=...`)."""
    migrate.upgrade(db)
    engine = create_db_engine(db)
    with engine.connect() as conn:
        ctx = MigrationContext.configure(
            conn, opts={"compare_type": True, "compare_server_default": True}
        )
        diff = compare_metadata(ctx, metadata)
    engine.dispose()
    assert diff == []


def test_upgrade_is_noop_at_head_and_needs_no_backup(db: Path) -> None:
    migrate.upgrade(db)
    migrate.upgrade(db)
    assert not (db.parent / "backups").exists()


def test_connection_pragmas(store: Store) -> None:
    with store.engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_failed_transaction_rolls_back_ddl(db: Path) -> None:
    """Our BEGIN handling makes DDL transactional (what keeps migrations all-or-nothing)."""
    engine = create_db_engine(db)

    def failing_migration() -> None:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE half_done (x INTEGER)"))
            raise RuntimeError("migration step failed")

    with pytest.raises(RuntimeError):
        failing_migration()
    assert "half_done" not in inspect(engine).get_table_names()
    engine.dispose()


def test_backup_is_consistent_and_rotated(store: Store, db: Path, tmp_path: Path) -> None:
    store.upsert_device(DeviceInfo("desk-01", state="online", last_seen=T0))
    dest = tmp_path / "bk"
    paths = [migrate.backup(db, dest, prefix=f"p{i}", keep=1) for i in range(2)]
    assert all(p.exists() for p in paths)
    copy = Store(create_db_engine(paths[0]))
    assert copy.devices()[0].device_id == "desk-01"
    copy.close()
    # rotation keeps only the newest per prefix
    migrate.backup(db, dest, prefix="p0", keep=1)
    assert len(list(dest.glob("p0-*.db"))) == 1


def test_ms_roundtrip() -> None:
    assert from_ms(to_ms(T0)) == T0


def test_devices_and_telemetry(store: Store) -> None:
    device = DeviceInfo("desk-01", state="online", fw="0.1.0", rssi=-60, sensors={"co2": "ok"})
    for i in range(3):
        device.last_seen = T0 + timedelta(minutes=i)
        sample = TelemetrySample("desk-01", device.last_seen, 800.0 + i, 5.0, None, 24.5, 55.0)
        store.add_telemetry(sample, device)
    assert store.devices()[0].fw == "0.1.0"
    assert store.devices()[0].last_seen == T0 + timedelta(minutes=2)
    samples = store.telemetry_since(T0 + timedelta(minutes=1))
    assert [s.co2_ppm for s in samples] == [801.0, 802.0]
    assert samples[0].lux is None


def test_reminders_upsert_and_clear_active(store: Store) -> None:
    def rec(minute: int, status: ReminderStatus) -> ReminderRecord:
        r = Reminder(ReminderKind.MOVE, "lý do", Priority.MEDIUM, T0 + timedelta(minutes=minute))
        return ReminderRecord(r, status)

    done, active = rec(0, ReminderStatus.ACTIVE), rec(5, ReminderStatus.ACTIVE)
    store.save_reminders([done, active])
    done.status, done.resolved_at = ReminderStatus.DONE, T0 + timedelta(minutes=1)
    store.save_reminders([done])
    assert store.clear_active_reminders(T0 + timedelta(hours=1)) == 1

    newest, oldest = store.recent_reminders(10)
    assert (newest.reminder.id, newest.status) == (active.reminder.id, ReminderStatus.CLEARED)
    assert (oldest.status, oldest.resolved_at) == (ReminderStatus.DONE, done.resolved_at)
    assert oldest.reminder.reason == "lý do"


def test_state_presence_and_prune(store: Store) -> None:
    assert store.get_state("hub") is None
    store.set_state("hub", {"a": 1}, T0)
    store.set_state("hub", {"a": 2}, T0)
    assert store.get_state("hub") == {"a": 2}

    device = DeviceInfo("desk-01", last_seen=T0)
    store.add_telemetry(TelemetrySample("desk-01", T0, 900, None, None, None, None), device)
    store.log_presence(Presence.SITTING, "manual", T0)
    result = store.prune(
        telemetry_before=T0 + timedelta(seconds=1), reminders_before=T0 + timedelta(seconds=1)
    )
    assert (result.telemetry, result.presence) == (1, 1)
    assert store.counts()["telemetry"] == 0


def test_cli_upgrade_status_backup(
    db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main(["--db", str(db), "upgrade"])
    main(["--db", str(db), "status"])
    assert "OK" in capsys.readouterr().out
    main(["--db", str(db), "backup", "--dest", str(tmp_path / "bk"), "--keep", "3"])
    assert len(list((tmp_path / "bk").glob("desksense-*.db"))) == 1
    main(["--db", str(db), "downgrade", "base"])
    main(["--db", str(db), "status"])
    assert "BEHIND" in capsys.readouterr().out
