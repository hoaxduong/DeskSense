"""Virtual sensor node: a simulated room that talks MQTT exactly like the ESP32.

    uv run python -m desksense.sim            # settings from DESKSENSE_SIM_* / .env

It publishes `desksense/v1/<id>/status` (retained, with an offline LWT) and `…/telemetry`
every `interval_s`, and obeys `…/cmd`:

    {"op": "set", "args": {"window": true, "purifier": false, "lamp": true}}
    {"op": "sim_scenario", "args": {"name": "stuffy" | "smoky" | "dark" | "reset"}}

The hub forwards those from the dashboard (POST /api/devices/<id>/cmd) and sends `set`
itself when a ventilate / purifier / light reminder is answered "Đã làm". The person in the
room is whatever presence the hub currently reports (camera or manual), read over HTTP.
"""

from __future__ import annotations

import json
import logging
import random
import signal
import threading
import time
import urllib.request
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from desksense.sim.model import Room

log = logging.getLogger("desksense.sim")

FW = "sim-0.1.0"
OCCUPIED = {"sitting", "standing"}


class SimSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DESKSENSE_SIM_", env_file=".env", extra="ignore")

    device_id: str = "sim-room"
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None  # Mosquitto ACL: username == device_id
    mqtt_password: SecretStr | None = None
    hub_url: str = "http://localhost:8000"
    interval_s: float = 5.0
    speed: float = 1.0  # simulated seconds per real second (demo: 10-30)
    timezone: str = "Asia/Ho_Chi_Minh"
    log_level: str = "INFO"


class VirtualSensor:
    def __init__(self, settings: SimSettings) -> None:
        self.s = settings
        self.room = Room()
        self.lock = threading.Lock()
        self.rng = random.Random()
        self.tz = ZoneInfo(settings.timezone)
        self.people = 0
        self.stop_event = threading.Event()
        base = f"desksense/v1/{settings.device_id}"
        self.t_status, self.t_telemetry, self.t_cmd = (
            f"{base}/status",
            f"{base}/telemetry",
            f"{base}/cmd",
        )
        self.client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=settings.device_id)
        username = settings.mqtt_username or settings.device_id
        password = settings.mqtt_password.get_secret_value() if settings.mqtt_password else None
        if password is not None:
            self.client.username_pw_set(username, password)
        self.client.will_set(
            self.t_status, json.dumps({"schema": 1, "state": "offline"}), qos=1, retain=True
        )
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    # MQTT -----------------------------------------------------------------------------

    def _on_connect(self, client: mqtt.Client, _u: Any, _f: Any, rc: Any, _p: Any) -> None:
        if rc.is_failure:
            log.error("MQTT connect failed: %s", rc)
            return
        log.info("MQTT connected as %s", self.s.device_id)
        client.subscribe(self.t_cmd, qos=1)
        self.publish_status()

    def _on_message(self, _c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
        try:
            cmd = json.loads(msg.payload)
        except ValueError:
            return
        if not isinstance(cmd, dict):
            return
        op, args = cmd.get("op"), cmd.get("args") or {}
        if not isinstance(args, dict):
            return
        with self.lock:
            if op == "set":
                changed = self.room.set_actuators(**args)
            elif op == "sim_scenario":
                changed = self.room.apply_scenario(str(args.get("name", "")))
            else:
                log.info("Ignoring command %r", op)
                return
        log.info("cmd %s %s", op, args)
        if changed:
            self.publish_status()
            self.publish_telemetry()

    def publish_status(self) -> None:
        with self.lock:
            payload = {
                "schema": 1,
                "state": "online",
                "fw": FW,
                "rssi": -42,
                "sim": True,
                "scenario": self.room.scenario,
                "actuators": dict(self.room.actuators),
                "sensors": {"scd41": "ok", "pms5003": "ok", "bh1750": "ok", "sht40": "ok"},
            }
        self.client.publish(self.t_status, json.dumps(payload), qos=1, retain=True)

    def publish_telemetry(self) -> None:
        with self.lock:
            reading = self.room.reading(self._hour(), self.rng)
        payload = {"schema": 1, "ts": datetime.now(UTC).isoformat(), **reading}
        self.client.publish(self.t_telemetry, json.dumps(payload), qos=0)
        log.debug("telemetry %s", reading)

    # Loop -----------------------------------------------------------------------------

    def _hour(self) -> float:
        now = datetime.now(self.tz)
        return now.hour + now.minute / 60.0

    def _poll_presence(self) -> None:
        """The simulated person follows the hub's presence (camera or manual)."""
        try:
            with urllib.request.urlopen(f"{self.s.hub_url}/api/state", timeout=2) as r:
                state = json.load(r)
            self.people = 1 if state["presence"]["state"] in OCCUPIED else 0
        except Exception as exc:  # hub restarting: keep the last value
            log.debug("presence poll failed: %s", exc)

    def run(self) -> None:
        self.client.connect_async(self.s.mqtt_host, self.s.mqtt_port, keepalive=30)
        self.client.loop_start()
        last = time.monotonic()
        try:
            while not self.stop_event.wait(self.s.interval_s):
                now = time.monotonic()
                self._poll_presence()
                with self.lock:
                    self.room.step(
                        (now - last) * self.s.speed, people=self.people, local_hour=self._hour()
                    )
                last = now
                if self.client.is_connected():
                    self.publish_telemetry()
        finally:
            if self.client.is_connected():
                self.client.publish(
                    self.t_status, json.dumps({"schema": 1, "state": "offline"}), qos=1, retain=True
                ).wait_for_publish(2)
            self.client.disconnect()
            self.client.loop_stop()


def main() -> None:
    settings = SimSettings()
    logging.basicConfig(
        level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    sensor = VirtualSensor(settings)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: sensor.stop_event.set())
    log.info(
        "Virtual sensor %s -> mqtt://%s:%s (speed x%s)",
        settings.device_id,
        settings.mqtt_host,
        settings.mqtt_port,
        settings.speed,
    )
    sensor.run()


if __name__ == "__main__":
    main()
