from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from desksense.api.app import create_app
from desksense.api.autopilot import Autopilot
from desksense.api.devices import DeviceCommands
from desksense.config import Settings
from desksense.domain.models import Presence
from desksense.fall.alert import (
    FallAction,
    FallActionNotAllowedError,
    FallAlertNotActiveError,
    FallMonitor,
    FallOutcome,
    FallStatus,
)
from desksense.fall.detector import CsiSample, DetectorEvent, FallDetector
from desksense.service import Hub
from desksense.sim.wifi import Activity, CsiModel

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
RATE = 10


def run_model(
    model: CsiModel, activity: Activity, seconds: float, scenario: str | None = None, at: float = 3
) -> list[DetectorEvent]:
    """Drive the virtual room's CSI through the hub's detector."""
    det = FallDetector()
    events = []
    for i in range(int(seconds * RATE)):
        t = i / RATE
        if scenario and abs(t - at) < 1e-9:
            model.apply(scenario, t)
        ev = det.add(CsiSample(T0 + timedelta(seconds=t), model.sample(t, activity)))
        if ev:
            events.append(ev)
    return events


@pytest.mark.parametrize("seed", range(30))
def test_fall_from_virtual_room_is_detected(seed: int) -> None:
    # Stands up, walks toward the door, then falls: only the fall counts.
    events = run_model(CsiModel(random.Random(seed)), "sitting", 22, "fall")
    assert [e.kind for e in events] == ["fall"]
    assert 0.55 <= events[0].confidence <= 0.99
    assert (events[0].at - T0).total_seconds() == pytest.approx(3 + 4.5 + 0.6, abs=0.2)


def test_fall_story_phases() -> None:
    model = CsiModel(random.Random(0))
    assert model.phase(0) is None
    model.apply("fall", 10)
    names = [p[0] for t in range(10, 26) if (p := model.phase(t))]
    assert names[0] == "stand_up"
    assert names[-1] == "fallen"
    assert "walk" in names
    model.apply("get_up", 30)
    assert model.phase(31) is None
    assert not model.fallen


@pytest.mark.parametrize("seed", range(20))
def test_dropped_bag_is_rejected_not_a_fall(seed: int) -> None:
    events = run_model(CsiModel(random.Random(seed)), "sitting", 12, "drop")
    assert [e.kind for e in events] == ["rejected"]
    assert "vẫn cử động" in events[0].reason


@pytest.mark.parametrize("activity", ["sitting", "standing", "away"])
def test_normal_activity_raises_nothing(activity: Activity) -> None:
    assert run_model(CsiModel(random.Random(3)), activity, 120) == []


def test_gradual_rise_is_rejected() -> None:
    det = FallDetector()
    events = []
    # Walking hard, then a spike that is not much above it, then stillness.
    for i in range(100):
        t = i / RATE
        m = 3.0 if t < 3 else (6.0 if t < 3.1 else 0.1)
        if e := det.add(CsiSample(T0 + timedelta(seconds=t), m)):
            events.append(e)
    assert [e.kind for e in events] == ["rejected"]
    assert "tăng dần" in events[0].reason


def test_activity_level() -> None:
    det = FallDetector()
    for i in range(30):
        det.add(CsiSample(T0 + timedelta(seconds=i / RATE), 2.5))
    assert det.level(T0 + timedelta(seconds=2.9)) == "active"
    assert det.level(T0 + timedelta(minutes=5)) == "none"


# ---- alert flow ----------------------------------------------------------------------


def test_alert_flow_checking_alerting_ack_resolve() -> None:
    mon = FallMonitor(["Con gái", "Hàng xóm"])
    alert = mon.detect("sim-room", T0, 0.9, 8.0, T0)
    assert alert is not None
    assert alert.status is FallStatus.CHECKING
    assert mon.detect("sim-room", T0, 0.9, 8.0, T0) is None  # one open alert at a time

    assert not mon.tick(T0 + timedelta(seconds=29))
    with pytest.raises(FallActionNotAllowedError):
        mon.respond(alert.id, FallAction.ACKNOWLEDGE, T0)

    assert mon.tick(T0 + timedelta(seconds=30))
    assert alert.status is FallStatus.ALERTING
    assert {n.to for n in alert.notifications} == {"Con gái", "Hàng xóm"}
    assert alert.rounds == 1

    # Nobody answers: repeated every 60 s, at most 3 rounds.
    for s in range(31, 400):
        mon.tick(T0 + timedelta(seconds=s))
    assert alert.rounds == 3
    assert len(alert.notifications) == 6

    mon.respond(alert.id, FallAction.ACKNOWLEDGE, T0 + timedelta(seconds=400), by="Hàng xóm")
    assert alert.status is FallStatus.ACKNOWLEDGED
    assert alert.acknowledged_by == "Hàng xóm"
    assert alert.notifications[-1].to == "Con gái"  # the others hear who is coming

    mon.respond(alert.id, FallAction.RESOLVE, T0 + timedelta(seconds=500))
    assert alert.status is FallStatus.RESOLVED
    assert alert.outcome is FallOutcome.HELPED
    assert mon.active is None
    with pytest.raises(FallAlertNotActiveError):
        mon.respond(alert.id, FallAction.OK, T0)


def test_person_says_ok_before_countdown_ends() -> None:
    mon = FallMonitor(["Gia đình"])
    alert = mon.detect("sim-room", T0, 0.9, 8.0, T0)
    assert alert is not None
    mon.respond(alert.id, FallAction.OK, T0 + timedelta(seconds=5))
    assert alert.outcome is FallOutcome.OK
    assert alert.notifications == []  # nobody was bothered
    assert not mon.tick(T0 + timedelta(minutes=5))


def test_snapshot_roundtrip_keeps_open_alert() -> None:
    mon = FallMonitor(["Gia đình"])
    alert = mon.detect("sim-room", T0, 0.9, 8.0, T0)
    assert alert is not None
    mon.tick(T0 + timedelta(seconds=31))
    other = FallMonitor(["Gia đình"])
    other.restore(mon.snapshot())
    assert other.active is not None
    assert other.active.id == alert.id
    assert other.active.status is FallStatus.ALERTING
    assert other.active.notifications[0].text == alert.notifications[0].text


# ---- hub + API -------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def sim_hub() -> tuple[Hub, Clock]:
    clock = Clock()
    hub = Hub(clock=clock, sensor_source="sim")
    hub.on_mqtt("sim-room", "status", {"schema": 1, "state": "online", "sim": True})
    return hub, clock


def feed_fall(hub: Hub, clock: Clock, device: str = "sim-room") -> None:
    model = CsiModel(random.Random(0))
    for i in range(48):  # 24 s of 0.5 s messages
        if i == 6:
            model.apply("fall", i * 0.5)
        clock.now += timedelta(seconds=0.5)
        motion = [model.sample(i * 0.5 + k / RATE, "sitting") for k in range(1, 6)]
        hub.on_mqtt(device, "csi", {"schema": 1, "rate_hz": RATE, "motion": motion})


def test_hub_raises_alert_and_suppresses_reminders() -> None:
    hub, clock = sim_hub()
    hub.set_presence(Presence.SITTING)
    hub.demo("thirsty")
    assert hub.arbiter.active is not None
    feed_fall(hub, clock)
    assert hub.fall.active is not None
    assert hub.arbiter.active is None  # no "drink water" while on the floor
    assert hub.wifi.level(clock.now) == "still"


def test_hub_ignores_csi_from_other_source() -> None:
    hub, clock = sim_hub()
    hub.set_sensor_source("real")
    feed_fall(hub, clock)
    assert hub.fall.current is None


def test_hub_ignores_malformed_csi() -> None:
    hub, _clock = sim_hub()
    for bad in (
        {"motion": "x"},
        {"motion": [1, -2]},
        {"motion": []},
        {"motion": [1], "rate_hz": 0},
    ):
        hub.on_mqtt("sim-room", "csi", bad)
    assert hub.wifi.device_id is None


def test_api_flow_and_virtual_person_gets_up() -> None:
    clock = Clock()
    hub = Hub(clock=clock, sensor_source="sim")
    app = create_app(Settings(mqtt_enabled=False, web_dir=None, tick_seconds=3600), hub)
    sent: list[tuple[str, dict]] = []
    app.state.commands.sink = lambda d, p: sent.append((d, p)) or True
    client = TestClient(app)
    with client:
        hub.on_mqtt("sim-room", "status", {"schema": 1, "state": "online", "sim": True})
        feed_fall(hub, clock)
        state = client.get("/api/state").json()
        fall = state["fall"]
        assert fall["status"] == "checking"
        assert state["wifi"]["last_event"]["kind"] == "fall"
        assert len(client.get("/api/csi?seconds=30").json()) > 50

        r = client.post(f"/api/falls/{fall['id']}/respond", json={"action": "acknowledge"})
        assert r.status_code == 409

        clock.now += timedelta(seconds=31)
        hub.fall_tick()
        state = client.get("/api/state").json()
        assert state["fall"]["status"] == "alerting"
        assert len(state["fall"]["notifications"]) == 2

        r = client.post(f"/api/falls/{fall['id']}/respond", json={"action": "acknowledge"})
        assert r.json()["acknowledged_by"] == "Gia đình"
        r = client.post(f"/api/falls/{fall['id']}/respond", json={"action": "resolve"})
        assert r.json()["outcome"] == "helped"
        assert sent[-1][1]["args"] == {"name": "get_up"}

        assert (
            client.post(f"/api/falls/{fall['id']}/respond", json={"action": "ok"}).status_code
            == 404
        )
        assert client.get("/api/state").json()["fall"]["status"] == "resolved"
        clock.now += timedelta(minutes=3)
        assert client.get("/api/state").json()["fall"] is None
        assert len(client.get("/api/falls").json()) == 1


def test_autopilot_handles_fall_alert() -> None:
    hub, clock = sim_hub()
    hub.set_presence(Presence.SITTING)
    commands = DeviceCommands()
    commands.sink = lambda d, p: True
    seen: set[str] = set()
    for seed in range(6):
        pilot = Autopilot(hub, commands, random.Random(seed))
        feed_fall(hub, clock)
        alert = hub.fall.active
        assert alert is not None
        for _ in range(200):
            clock.now += timedelta(seconds=1)
            hub.fall_tick()
            if (e := pilot.step()) is not None:
                seen.add(e)
            if hub.fall.active is None:
                break
        assert hub.fall.active is None
        clock.now += timedelta(seconds=10)
    assert "fall_resolve" in seen
