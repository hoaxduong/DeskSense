from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from desksense.api.autopilot import Autopilot
from desksense.api.devices import DeviceCommands
from desksense.domain.models import Presence
from desksense.service import Hub


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def setup() -> tuple[Hub, Autopilot, Clock, list[tuple[str, dict]]]:
    clock = Clock()
    hub = Hub(clock=clock)
    sent: list[tuple[str, dict]] = []
    commands = DeviceCommands()
    commands.sink = lambda device_id, payload: sent.append((device_id, payload)) or True
    hub.on_mqtt(
        "sim-room",
        "status",
        {"schema": 1, "state": "online", "sim": True, "actuators": {"window": False}},
    )
    pilot = Autopilot(hub, commands, random.Random(1), first_after=(1, 1), gap=(5, 5))
    return hub, pilot, clock, sent


def test_idle_outside_demo_mode() -> None:
    hub, pilot, clock, sent = setup()
    clock.now += timedelta(minutes=5)
    assert pilot.step() is None
    assert sent == []
    hub.set_sensor_source("sim")
    hub.set_demo_auto(False)
    assert pilot.step() is None


def test_fires_random_events_and_resolves_reminders() -> None:
    hub, pilot, clock, _ = setup()
    hub.set_sensor_source("sim")
    hub.set_presence(Presence.SITTING)
    events: list[str] = []
    for _ in range(200):
        clock.now += timedelta(seconds=2)
        if (e := pilot.step()) is not None:
            events.append(e)
    fired = [e for e in events if e != "resolve"]
    assert len(fired) > 10
    assert len(set(fired)) >= 4
    assert hub.demo_event is not None
    # Every reminder that came up was eventually dealt with by the virtual person.
    if any(e in ("sit_long", "thirsty") for e in fired):
        assert "resolve" in events
