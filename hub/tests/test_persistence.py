"""Hub state survives a restart (deploy, crash) through the Store."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from desksense.db.store import Store
from desksense.domain.models import Presence, ReminderKind, UserResponse
from desksense.engine.arbiter import ReminderStatus
from desksense.service import Hub


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


HIGH_CO2 = {"schema": 1, "co2_ppm": 1250, "lux": 600, "pm25_ugm3": 5}


def boot(db: Path, clock: FakeClock) -> Hub:
    hub = Hub(clock=clock, store=Store.open(db))
    hub.restore()
    return hub


def test_restart_keeps_history_cooldowns_presence_and_samples(tmp_path: Path) -> None:
    db, clock = tmp_path / "d.db", FakeClock()
    hub = boot(db, clock)
    hub.on_mqtt("desk-01", "status", {"state": "online", "fw": "0.1.0"})
    hub.on_mqtt("desk-01", "telemetry", HIGH_CO2)
    hub.set_presence(Presence.SITTING)
    active = hub.arbiter.active
    assert active is not None
    assert active.reminder.kind is ReminderKind.VENTILATE
    hub.respond(active.reminder.id, UserResponse.SNOOZE)
    hub.store.close()  # type: ignore[union-attr]

    clock.now += timedelta(minutes=1)  # quick restart (deploy)
    hub2 = boot(db, clock)
    assert hub2.presence is Presence.SITTING
    assert hub2.seated_since == hub.seated_since
    assert hub2.arbiter.history[0].status is ReminderStatus.SNOOZED
    assert hub2.env.devices["desk-01"].fw == "0.1.0"
    assert hub2.env.latest() is not None
    # Cooldown survived: CO2 still high, but the snoozed reminder must not come back yet
    hub2.on_mqtt("desk-01", "telemetry", HIGH_CO2)
    assert hub2.arbiter.active is None
    clock.now += timedelta(minutes=10)
    hub2.on_mqtt("desk-01", "telemetry", HIGH_CO2)
    assert hub2.arbiter.active is not None
    hub2.store.close()  # type: ignore[union-attr]


def test_reminder_active_at_shutdown_is_cleared(tmp_path: Path) -> None:
    db, clock = tmp_path / "d.db", FakeClock()
    hub = boot(db, clock)
    hub.on_mqtt("desk-01", "telemetry", HIGH_CO2)
    hub.set_presence(Presence.SITTING)
    assert hub.arbiter.active is not None
    hub.store.close()  # type: ignore[union-attr]

    hub2 = boot(db, clock)
    assert hub2.arbiter.active is None
    assert hub2.arbiter.history[0].status is ReminderStatus.CLEARED
    hub2.store.close()  # type: ignore[union-attr]


def test_presence_not_restored_after_long_downtime(tmp_path: Path) -> None:
    db, clock = tmp_path / "d.db", FakeClock()
    hub = boot(db, clock)
    hub.set_presence(Presence.SITTING)
    hub.store.close()  # type: ignore[union-attr]

    clock.now += timedelta(hours=2)
    hub2 = boot(db, clock)
    assert hub2.presence is Presence.UNKNOWN
    hub2.store.close()  # type: ignore[union-attr]


class BrokenStore:
    def __getattr__(self, name: str) -> Any:
        def fail(*_: Any, **__: Any) -> None:
            raise OSError("disk I/O error")

        return fail


def test_database_errors_do_not_break_the_hub() -> None:
    hub = Hub(clock=FakeClock(), store=cast(Store, BrokenStore()))
    hub.on_mqtt("desk-01", "telemetry", HIGH_CO2)
    hub.set_presence(Presence.SITTING)
    assert hub.arbiter.active is not None
    hub.housekeeping()
