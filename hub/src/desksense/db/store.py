"""Repository: the only module that knows SQL. Maps domain objects <-> rows.

Called from the asyncio loop (single writer). Each method is one short transaction;
with WAL + synchronous=NORMAL that is well under a millisecond, so no executor hop.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, delete, func, insert, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from desksense.db import migrate
from desksense.db.engine import create_db_engine
from desksense.db.schema import devices, hub_state, presence_log, reminders, telemetry
from desksense.domain.models import Presence, Priority, Reminder, ReminderKind
from desksense.engine.arbiter import ReminderRecord, ReminderStatus
from desksense.sensors.aggregator import DeviceInfo, TelemetrySample

log = logging.getLogger(__name__)


def to_ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, UTC)


def _opt_ms(dt: datetime | None) -> int | None:
    return None if dt is None else to_ms(dt)


def _opt_dt(ms: int | None) -> datetime | None:
    return None if ms is None else from_ms(ms)


@dataclass(frozen=True, slots=True)
class PruneResult:
    telemetry: int
    reminders: int
    presence: int


class Store:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @classmethod
    def open(cls, path: Path) -> Store:
        """Migrate to the latest schema, then open."""
        migrate.upgrade(path)
        return cls(create_db_engine(path))

    def close(self) -> None:
        self.engine.dispose()

    # ---- devices & telemetry -------------------------------------------
    def upsert_device(self, device: DeviceInfo) -> None:
        with self.engine.begin() as conn:
            self._upsert_device(conn, device)

    def add_telemetry(self, sample: TelemetrySample, device: DeviceInfo) -> None:
        with self.engine.begin() as conn:
            self._upsert_device(conn, device)
            conn.execute(
                insert(telemetry).values(
                    device_id=sample.device_id,
                    ts_ms=to_ms(sample.received_at),
                    co2_ppm=sample.co2_ppm,
                    pm25_ugm3=sample.pm25_ugm3,
                    lux=sample.lux,
                    temp_c=sample.temp_c,
                    rh=sample.rh,
                )
            )

    @staticmethod
    def _upsert_device(conn: Any, d: DeviceInfo) -> None:
        values = {
            "state": d.state,
            "fw": d.fw,
            "rssi": d.rssi,
            "sensors": d.sensors,
            "last_seen_ms": _opt_ms(d.last_seen),
        }
        stmt = sqlite_insert(devices).values(device_id=d.device_id, **values)
        conn.execute(stmt.on_conflict_do_update(index_elements=["device_id"], set_=values))

    def devices(self) -> list[DeviceInfo]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(devices).order_by(devices.c.device_id)).all()
        return [
            DeviceInfo(
                device_id=r.device_id,
                state=r.state,
                fw=r.fw,
                rssi=r.rssi,
                sensors=dict(r.sensors or {}),
                last_seen=_opt_dt(r.last_seen_ms),
            )
            for r in rows
        ]

    def telemetry_since(self, since: datetime) -> list[TelemetrySample]:
        """Oldest first."""
        stmt = select(telemetry).where(telemetry.c.ts_ms >= to_ms(since)).order_by(telemetry.c.id)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [
            TelemetrySample(
                device_id=r.device_id,
                received_at=from_ms(r.ts_ms),
                co2_ppm=r.co2_ppm,
                pm25_ugm3=r.pm25_ugm3,
                lux=r.lux,
                temp_c=r.temp_c,
                rh=r.rh,
            )
            for r in rows
        ]

    # ---- reminders -----------------------------------------------------
    def save_reminders(self, records: Iterable[ReminderRecord]) -> None:
        rows = [
            {
                "id": rec.reminder.id,
                "kind": rec.reminder.kind.value,
                "priority": int(rec.reminder.priority),
                "reason": rec.reminder.reason,
                "status": rec.status.value,
                "created_ms": to_ms(rec.reminder.created_at),
                "resolved_ms": _opt_ms(rec.resolved_at),
            }
            for rec in records
        ]
        if not rows:
            return
        stmt = sqlite_insert(reminders)
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={"status": stmt.excluded.status, "resolved_ms": stmt.excluded.resolved_ms},
        )
        with self.engine.begin() as conn:
            conn.execute(stmt, rows)

    def recent_reminders(self, limit: int) -> list[ReminderRecord]:
        """Newest first. Rows with a kind/status this version does not know are skipped."""
        stmt = select(reminders).order_by(reminders.c.created_ms.desc()).limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).all()
        out: list[ReminderRecord] = []
        for r in rows:
            try:
                reminder = Reminder(
                    kind=ReminderKind(r.kind),
                    reason=r.reason,
                    priority=Priority(r.priority),
                    created_at=from_ms(r.created_ms),
                    id=r.id,
                )
                status = ReminderStatus(r.status)
            except ValueError:
                log.warning("Skipping reminder %s with unknown kind/status", r.id)
                continue
            out.append(ReminderRecord(reminder, status, _opt_dt(r.resolved_ms)))
        return out

    def clear_active_reminders(self, now: datetime) -> int:
        """Reminders left ACTIVE by a previous run end as CLEARED (nobody answered them)."""
        stmt = (
            update(reminders)
            .where(reminders.c.status == ReminderStatus.ACTIVE.value)
            .values(status=ReminderStatus.CLEARED.value, resolved_ms=to_ms(now))
        )
        with self.engine.begin() as conn:
            return conn.execute(stmt).rowcount

    # ---- presence --------------------------------------------------------
    def log_presence(self, state: Presence, source: str, since: datetime) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                insert(presence_log).values(state=state.value, source=source, since_ms=to_ms(since))
            )

    # ---- key/value runtime state ------------------------------------------
    def get_state(self, key: str) -> dict[str, Any] | None:
        with self.engine.connect() as conn:
            value = conn.execute(select(hub_state.c.value).where(hub_state.c.key == key)).scalar()
        return dict(value) if isinstance(value, dict) else None

    def set_state(self, key: str, value: dict[str, Any], now: datetime) -> None:
        stmt = sqlite_insert(hub_state).values(key=key, value=value, updated_ms=to_ms(now))
        stmt = stmt.on_conflict_do_update(
            index_elements=["key"],
            set_={"value": stmt.excluded.value, "updated_ms": stmt.excluded.updated_ms},
        )
        with self.engine.begin() as conn:
            conn.execute(stmt)

    # ---- housekeeping ----------------------------------------------------
    def prune(self, *, telemetry_before: datetime, reminders_before: datetime) -> PruneResult:
        with self.engine.begin() as conn:
            t = conn.execute(delete(telemetry).where(telemetry.c.ts_ms < to_ms(telemetry_before)))
            r = conn.execute(
                delete(reminders).where(reminders.c.created_ms < to_ms(reminders_before))
            )
            p = conn.execute(
                delete(presence_log).where(presence_log.c.since_ms < to_ms(reminders_before))
            )
        return PruneResult(t.rowcount, r.rowcount, p.rowcount)

    def counts(self) -> dict[str, int]:
        with self.engine.connect() as conn:
            return {
                t.name: conn.execute(select(func.count()).select_from(t)).scalar_one()
                for t in (devices, telemetry, reminders, presence_log, hub_state)
            }
