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


def test_device_commands_only_switch_declared_actuators() -> None:
    client, hub, _ = make()
    sent: list[tuple[str, dict]] = []
    with client:
        commands = client.app.state.commands  # type: ignore[attr-defined]
        hub.on_mqtt("desk-01", "status", {"schema": 1, "state": "online"})
        hub.on_mqtt(
            "sim-room",
            "status",
            {"schema": 1, "state": "online", "sim": True, "actuators": {"window": False}},
        )
        body = {"op": "set", "args": {"window": True}}

        assert client.post("/api/devices/nope/cmd", json=body).status_code == 404
        # A plain sensor node declares no actuators: nothing to switch.
        assert client.post("/api/devices/desk-01/cmd", json=body).status_code == 422
        assert (
            client.post(
                "/api/devices/desk-01/cmd", json={"op": "sim_scenario", "args": {"name": "dark"}}
            ).status_code
            == 422
        )
        assert client.post("/api/devices/sim-room/cmd", json=body).status_code == 503  # no MQTT

        commands.sink = lambda device_id, payload: sent.append((device_id, payload)) or True
        r = client.post("/api/devices/sim-room/cmd", json=body)
        assert r.status_code == 202
        assert sent[-1][0] == "sim-room"
        assert sent[-1][1]["op"] == "set"
        assert sent[-1][1]["args"] == {"window": True}
        bad = {"op": "set", "args": {"heater": True}}
        assert client.post("/api/devices/sim-room/cmd", json=bad).status_code == 422
        assert client.post("/api/devices/sim-room/cmd", json={"op": "reboot"}).status_code == 422

        devices = {d["device_id"]: d for d in client.get("/api/state").json()["devices"]}
        assert devices["sim-room"]["simulated"] is True
        assert devices["sim-room"]["actuators"] == {"window": False}
        assert devices["desk-01"]["simulated"] is False

        hub.on_mqtt("sim-room", "status", {"schema": 1, "state": "offline"})
        assert client.post("/api/devices/sim-room/cmd", json=body).status_code == 409


def test_done_on_purifier_reminder_switches_the_virtual_purifier_on() -> None:
    client, hub, _ = make()
    sent: list[tuple[str, dict]] = []
    with client:
        client.app.state.commands.sink = (  # type: ignore[attr-defined]
            lambda device_id, payload: sent.append((device_id, payload)) or True
        )
        hub.on_mqtt(
            "sim-room",
            "status",
            {"schema": 1, "state": "online", "sim": True, "actuators": {"purifier": False}},
        )
        hub.on_mqtt("sim-room", "telemetry", {"schema": 1, "pm25_ugm3": 80, "lux": 600})
        client.put("/api/sensor-source", json={"source": "sim"})
        reminder = client.put("/api/presence", json={"state": "sitting"}).json()["active_reminder"]
        assert reminder["kind"] == "purifier_on"

        client.post(f"/api/reminders/{reminder['id']}/response", json={"action": "done"})
        assert sent == [("sim-room", sent[0][1])]
        assert sent[0][1]["args"] == {"purifier": True}


def test_reminder_suggests_a_connected_appliance_and_switches_it_on() -> None:
    client, hub, _ = make()
    sent: list[tuple[str, dict]] = []
    with client:
        client.app.state.commands.sink = (  # type: ignore[attr-defined]
            lambda device_id, payload: sent.append((device_id, payload)) or True
        )
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "pm25_ugm3": 80, "lux": 600})
        reminder = client.put("/api/presence", json={"state": "sitting"}).json()["active_reminder"]
        assert reminder["kind"] == "purifier_on"
        assert reminder["suggestion"] is None  # nothing that can purify is connected

        # A smart plug announces a purifier; the virtual room's one is not used in real mode.
        for dev, sim in (("sim-room", True), ("plug-1", False)):
            hub.on_mqtt(
                dev,
                "status",
                {"schema": 1, "state": "online", "sim": sim, "actuators": {"purifier": False}},
            )
        active = client.get("/api/state").json()["active_reminder"]
        assert active["suggestion"] == {"device_id": "plug-1", "actuator": "purifier"}

        r = client.post(
            f"/api/reminders/{reminder['id']}/response",
            json={"action": "done", "use_suggestion": True},
        )
        assert r.status_code == 200
        assert [(d, p["op"], p["args"]) for d, p in sent] == [("plug-1", "set", {"purifier": True})]
        history = client.get("/api/reminders").json()
        assert history[0].get("suggestion") is None


def test_no_suggestion_when_the_appliance_is_already_on() -> None:
    client, hub, _ = make()
    with client:
        hub.on_mqtt(
            "plug-1", "status", {"schema": 1, "state": "online", "actuators": {"purifier": True}}
        )
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "pm25_ugm3": 80, "lux": 600})
        reminder = client.put("/api/presence", json={"state": "sitting"}).json()["active_reminder"]
        assert reminder["kind"] == "purifier_on"
        assert reminder["suggestion"] is None


def test_sensor_source_switches_between_real_and_virtual_readings() -> None:
    client, hub, _clock = make()
    with client:
        client.put("/api/presence", json={"state": "sitting"})
        hub.on_mqtt("sim-room", "status", {"schema": 1, "state": "online", "sim": True})
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "co2_ppm": 600})
        hub.on_mqtt("sim-room", "telemetry", {"schema": 1, "co2_ppm": 1500})

        state = client.get("/api/state").json()
        assert state["sensor_source"] == "real"
        assert state["env"]["co2_ppm"] == 600  # the virtual room does not leak into real mode

        state = client.put("/api/sensor-source", json={"source": "sim"}).json()
        assert state["sensor_source"] == "sim"
        assert state["env"]["co2_ppm"] == 1500
        assert state["active_reminder"]["kind"] == "ventilate"
        assert all(p["co2_ppm"] == 1500 for p in client.get("/api/telemetry").json())

        assert client.put("/api/sensor-source", json={"source": "both"}).status_code == 422


def test_demo_mode_reminds_again_without_long_cooldowns() -> None:
    client, hub, clock = make()
    with client:
        client.put("/api/presence", json={"state": "sitting"})
        hub.on_mqtt("sim-room", "status", {"schema": 1, "state": "online", "sim": True})
        hub.on_mqtt("sim-room", "telemetry", {"schema": 1, "co2_ppm": 1500})
        state = client.put("/api/sensor-source", json={"source": "sim"}).json()
        reminder = state["active_reminder"]
        client.post(f"/api/reminders/{reminder['id']}/response", json={"action": "done"})

        clock.now += timedelta(seconds=20)
        hub.on_mqtt("sim-room", "telemetry", {"schema": 1, "co2_ppm": 1450})
        again = client.get("/api/state").json()["active_reminder"]
        assert again is not None
        assert again["kind"] == "ventilate"
        assert again["id"] != reminder["id"]


def test_demo_scenarios_drive_move_and_hydrate_reminders() -> None:
    client, _, _ = make()
    with client:
        assert client.post("/api/demo", json={"scenario": "sit_long"}).status_code == 409

        client.put("/api/sensor-source", json={"source": "sim"})
        client.put("/api/presence", json={"state": "sitting"})
        state = client.post("/api/demo", json={"scenario": "sit_long"}).json()
        assert state["presence"]["seated_minutes"] > 50
        move = state["active_reminder"]
        assert move["kind"] == "move"

        # A (simulated) stretch confirms it, like the camera would.
        state = client.post("/api/demo", json={"scenario": "stretch"}).json()
        assert state["last_action"]["kind"] == "stretch"
        assert state["last_action"]["confirmed"] == "move"
        assert state["presence"]["seated_minutes"] < 1

        state = client.post("/api/demo", json={"scenario": "thirsty"}).json()
        assert state["presence"]["minutes_since_hydrate"] > 60
        assert state["active_reminder"]["kind"] == "hydrate"
        state = client.post("/api/demo", json={"scenario": "drink"}).json()
        assert state["last_action"]["confirmed"] == "hydrate"
        assert state["active_reminder"] is None

        assert client.post("/api/demo", json={"scenario": "nap"}).status_code == 422


def _connect_ac(hub: Hub, client: TestClient, sent: list[tuple[str, dict]]) -> None:
    client.app.state.commands.sink = (  # type: ignore[attr-defined]
        lambda device_id, payload: sent.append((device_id, payload)) or True
    )
    hub.on_mqtt("ac-1", "status", {"schema": 1, "state": "online", "actuators": {"ac": False}})


def test_hot_room_suggests_the_air_conditioner() -> None:
    client, hub, _ = make()
    sent: list[tuple[str, dict]] = []
    with client:
        _connect_ac(hub, client, sent)
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "temp_c": 32.5, "lux": 600})
        reminder = client.put("/api/presence", json={"state": "sitting"}).json()["active_reminder"]
        assert reminder["kind"] == "cool_on"
        assert reminder["suggestion"] == {"device_id": "ac-1", "actuator": "ac"}
        assert sent == []  # asks first by default


def test_auto_devices_switches_on_without_asking() -> None:
    client, hub, _ = make()
    sent: list[tuple[str, dict]] = []
    with client:
        _connect_ac(hub, client, sent)
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "temp_c": 32.5, "lux": 600})
        client.put("/api/presence", json={"state": "sitting"})
        # Turning the mode on handles the reminder that is already showing.
        state = client.put("/api/auto-devices", json={"on": True}).json()
        assert state["auto_devices"] is True
        assert state["active_reminder"] is None
        assert state["auto_action"]["device_id"] == "ac-1"
        assert state["auto_action"]["kind"] == "cool_on"
        assert [(d, p["args"]) for d, p in sent] == [("ac-1", {"ac": True})]
        assert client.get("/api/reminders").json()[0]["status"] == "done"


def test_auto_devices_still_asks_when_nothing_matches() -> None:
    client, hub, _ = make()
    with client:
        client.put("/api/auto-devices", json={"on": True})
        hub.on_mqtt("desk-01", "telemetry", {"schema": 1, "pm25_ugm3": 80, "lux": 600})
        state = client.put("/api/presence", json={"state": "sitting"}).json()
        assert state["active_reminder"]["kind"] == "purifier_on"
        assert state["auto_action"] is None
