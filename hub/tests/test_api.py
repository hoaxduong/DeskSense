from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from desksense.api.app import create_app
from desksense.config import Settings
from desksense.service import Hub


class FakeClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def make() -> tuple[TestClient, Hub, FakeClock]:
    clock = FakeClock()
    hub = Hub(clock=clock)
    app = create_app(Settings(mqtt_enabled=False, web_dir=None, tick_seconds=3600), hub)
    return TestClient(app), hub, clock


def test_health_and_initial_state() -> None:
    client, _, _ = make()
    with client:
        assert client.get("/api/health").json()["status"] == "ok"
        state = client.get("/api/state").json()
        assert state["presence"]["state"] == "unknown"
        assert state["env"]["stale"] is True
        assert state["active_reminder"] is None


def test_telemetry_presence_reminder_and_response_flow() -> None:
    client, hub, clock = make()
    with client:
        hub.on_mqtt("desk-01", "status", {"schema": 1, "state": "online", "fw": "0.1.0"})
        hub.on_mqtt(
            "desk-01", "telemetry", {"schema": 1, "co2_ppm": 1250, "lux": 600, "pm25_ugm3": 5}
        )
        # Unknown presence => no reminder even with high CO2
        assert client.get("/api/state").json()["active_reminder"] is None

        state = client.put("/api/presence", json={"state": "sitting"}).json()
        reminder = state["active_reminder"]
        assert reminder["kind"] == "ventilate"
        assert "1250" in reminder["reason"]
        assert reminder["actions"] == ["done", "snooze", "dismiss"]
        assert state["devices"][0]["fw"] == "0.1.0"

        r = client.post(f"/api/reminders/{reminder['id']}/response", json={"action": "snooze"})
        assert r.status_code == 200
        assert r.json()["status"] == "snoozed"
        # Second click (other tab) is rejected
        r2 = client.post(f"/api/reminders/{reminder['id']}/response", json={"action": "done"})
        assert r2.status_code == 409

        history = client.get("/api/reminders").json()
        assert history[0]["status"] == "snoozed"
        points = client.get("/api/telemetry?minutes=60").json()
        assert points[0]["co2_ppm"] == 1250

        clock.now += timedelta(minutes=10)  # snooze over; sensor sends fresh data
        hub.on_mqtt("desk-01", "telemetry", {"co2_ppm": 1300})
        assert client.get("/api/state").json()["active_reminder"]["kind"] == "ventilate"


def test_invalid_sensor_values_are_dropped() -> None:
    client, hub, _ = make()
    with client:
        hub.on_mqtt("desk-01", "telemetry", {"co2_ppm": 99999, "lux": "bright", "rh": 55})
        env = client.get("/api/state").json()["env"]
        assert env["co2_ppm"] is None
        assert env["lux"] is None
        assert env["rh"] == 55


def test_invalid_payloads_rejected() -> None:
    client, _, _ = make()
    with client:
        assert client.put("/api/presence", json={"state": "flying"}).status_code == 422
        assert client.post("/api/reminders/x/response", json={"action": "maybe"}).status_code == 422
        assert client.get("/api/telemetry?minutes=0").status_code == 422
