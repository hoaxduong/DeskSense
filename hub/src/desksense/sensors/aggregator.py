"""Aggregates telemetry/status from ESP32 sensor nodes.

In-memory window (bounded) for the rules engine and live chart; the full history lives in
the database (desksense.db) and refills this window on start.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Literal

from desksense.domain.models import EnvReading

# Plausible physical ranges; values outside are treated as sensor errors (None).
_RANGES: dict[str, tuple[float, float]] = {
    "co2_ppm": (250, 10_000),
    "pm25_ugm3": (0, 1_000),
    "lux": (0, 200_000),
    "temp_c": (-20, 70),
    "rh": (0, 100),
}


def _value(payload: dict[str, Any], key: str) -> float | None:
    raw = payload.get(key)
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    lo, hi = _RANGES[key]
    return float(raw) if lo <= raw <= hi else None


@dataclass(frozen=True, slots=True)
class TelemetrySample:
    device_id: str
    received_at: datetime
    co2_ppm: float | None
    pm25_ugm3: float | None
    lux: float | None
    temp_c: float | None
    rh: float | None


@dataclass(slots=True)
class DeviceInfo:
    device_id: str
    state: str = "unknown"  # online | offline | unknown
    fw: str | None = None
    rssi: int | None = None
    sensors: dict[str, str] = field(default_factory=dict)
    last_seen: datetime | None = None
    # Virtual sensor (desksense.sim): accepts sim commands and reports its simulated
    # appliances. In memory only: the device's retained status restores it after a restart.
    simulated: bool = False
    actuators: dict[str, bool] = field(default_factory=dict)
    # Virtual room only: what the simulated person is doing in a scripted story (fall
    # scenario: stand_up, walk, falling, fallen) and since when.
    person: str | None = None
    person_at: datetime | None = None


SensorSource = Literal["real", "sim"]


@dataclass
class EnvAggregator:
    """Latest readings. Every sample is kept, but only those from devices of the selected
    source count: `real` = physical sensors, `sim` = virtual rooms (desksense.sim), so a
    demo never mixes with the real desk."""

    max_age: timedelta = timedelta(minutes=5)
    source: SensorSource = "real"
    retention: timedelta = timedelta(hours=24)
    samples: deque[TelemetrySample] = field(default_factory=lambda: deque(maxlen=20_000))
    devices: dict[str, DeviceInfo] = field(default_factory=dict)

    def ingest_telemetry(
        self, device_id: str, payload: dict[str, Any], now: datetime
    ) -> TelemetrySample:
        sample = TelemetrySample(
            device_id=device_id,
            received_at=now,
            co2_ppm=_value(payload, "co2_ppm"),
            pm25_ugm3=_value(payload, "pm25_ugm3"),
            lux=_value(payload, "lux"),
            temp_c=_value(payload, "temp_c"),
            rh=_value(payload, "rh"),
        )
        self.samples.append(sample)
        self._prune(now)
        device = self.devices.setdefault(device_id, DeviceInfo(device_id))
        device.last_seen = now
        if device.state != "offline":
            device.state = "online"
        return sample

    def ingest_status(self, device_id: str, payload: dict[str, Any], now: datetime) -> DeviceInfo:
        device = self.devices.setdefault(device_id, DeviceInfo(device_id))
        state = payload.get("state")
        if state in ("online", "offline"):
            device.state = state
        if isinstance(payload.get("fw"), str):
            device.fw = payload["fw"]
        if isinstance(payload.get("rssi"), int):
            device.rssi = payload["rssi"]
        if isinstance(payload.get("sensors"), dict):
            device.sensors = {str(k): str(v) for k, v in payload["sensors"].items()}
        if payload.get("sim") is True:
            device.simulated = True
        if isinstance(payload.get("actuators"), dict):
            device.actuators = {
                str(k): v for k, v in payload["actuators"].items() if isinstance(v, bool)
            }
        if "person" in payload:
            person, at = payload.get("person"), payload.get("person_at")
            device.person = person if isinstance(person, str) else None
            try:
                device.person_at = datetime.fromisoformat(at) if isinstance(at, str) else None
            except ValueError:
                device.person_at = None
        device.last_seen = now
        return device

    def restore(self, samples: list[TelemetrySample], devices: list[DeviceInfo]) -> None:
        """Refill from the database after a restart (samples oldest first)."""
        self.samples.extend(samples)
        for device in devices:
            self.devices.setdefault(device.device_id, device)

    def accepts(self, device_id: str) -> bool:
        device = self.devices.get(device_id)
        simulated = device is not None and device.simulated
        return simulated == (self.source == "sim")

    def latest(self) -> TelemetrySample | None:
        for s in reversed(self.samples):
            if self.accepts(s.device_id):
                return s
        return None

    def reading(self) -> EnvReading | None:
        """Latest environment snapshot for the rules engine (staleness is checked there)."""
        s = self.latest()
        if s is None:
            return None
        return EnvReading(
            measured_at=s.received_at,
            co2_ppm=s.co2_ppm,
            pm25_ugm3=s.pm25_ugm3,
            lux=s.lux,
            temp_c=s.temp_c,
        )

    def is_stale(self, now: datetime) -> bool:
        s = self.latest()
        return s is None or now - s.received_at > self.max_age

    def history(self, since: datetime) -> list[TelemetrySample]:
        return [s for s in self.samples if s.received_at >= since and self.accepts(s.device_id)]

    def _prune(self, now: datetime) -> None:
        cutoff = now - self.retention
        while self.samples and self.samples[0].received_at < cutoff:
            self.samples.popleft()
