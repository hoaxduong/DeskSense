"""MQTT adapter: subscribes to sensor node topics and hands messages to the asyncio loop.

paho runs its network loop in a background thread; every message is forwarded with
`loop.call_soon_threadsafe` so the Hub is only ever mutated from the event loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

from desksense.config import Settings

log = logging.getLogger(__name__)

MessageHandler = Callable[[str, str, dict[str, Any]], None]  # (device_id, kind, payload)

TOPICS = ("desksense/v1/+/telemetry", "desksense/v1/+/status", "desksense/v1/+/csi")


class MqttIngest:
    def __init__(
        self, settings: Settings, loop: asyncio.AbstractEventLoop, handler: MessageHandler
    ):
        self._settings = settings
        self._loop = loop
        self._handler = handler
        self._client = mqtt.Client(
            CallbackAPIVersion.VERSION2, client_id=f"desksense-hub-{settings.device_id}"
        )
        if settings.mqtt_username:
            password = settings.mqtt_password.get_secret_value() if settings.mqtt_password else None
            self._client.username_pw_set(settings.mqtt_username, password)
        self._client.reconnect_delay_set(min_delay=1, max_delay=60)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    def start(self) -> None:
        log.info("MQTT connecting to %s:%s", self._settings.mqtt_host, self._settings.mqtt_port)
        self._client.connect_async(self._settings.mqtt_host, self._settings.mqtt_port, keepalive=30)
        self._client.loop_start()

    def publish_cmd(self, device_id: str, payload: dict[str, Any]) -> bool:
        """Hub -> device command on `desksense/v1/<device_id>/cmd` (QoS 1, not retained)."""
        info = self._client.publish(
            f"desksense/v1/{device_id}/cmd", json.dumps(payload), qos=1, retain=False
        )
        return info.rc == mqtt.MQTT_ERR_SUCCESS

    def stop(self) -> None:
        self._client.disconnect()
        self._client.loop_stop()

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        if reason_code.is_failure:
            log.error("MQTT connect failed: %s", reason_code)
            return
        log.info("MQTT connected")
        for topic in TOPICS:
            client.subscribe(topic, qos=1)

    def _on_disconnect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        log.warning("MQTT disconnected: %s (auto-reconnect)", reason_code)

    def _on_message(self, client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        parts = msg.topic.split("/")
        if len(parts) != 4:  # desksense/v1/<device_id>/<kind>
            return
        _, _, device_id, kind = parts
        try:
            payload = json.loads(msg.payload)
        except (ValueError, UnicodeDecodeError):
            log.warning("Invalid JSON on %s", msg.topic)
            return
        if not isinstance(payload, dict):
            return
        self._loop.call_soon_threadsafe(self._handler, device_id, kind, payload)
