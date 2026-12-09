"""WiFi sensing input: CSI messages from sensing nodes -> samples, activity level, fall events.

MQTT `desksense/v1/<id>/csi` (docs/mqtt-topics.md):

    {"schema": 1, "rate_hz": 10, "motion": [0.52, 0.61, 0.48, 0.55, 0.50]}

`motion` holds the newest samples, oldest first, the last one taken when the message was sent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from desksense.fall.detector import (
    CsiSample,
    DetectorEvent,
    FallConfig,
    FallDetector,
    Level,
    expand,
)

MAX_SAMPLES_PER_MESSAGE = 50
# No CSI for this long: the sensing node is gone, stop reporting an activity level.
STALE_AFTER = timedelta(seconds=10)


@dataclass(frozen=True, slots=True)
class CsiBatch:
    device_id: str
    samples: list[CsiSample]


class WifiSensing:
    def __init__(self, config: FallConfig | None = None) -> None:
        self.config = config or FallConfig()
        self.detectors: dict[str, FallDetector] = {}
        self.device_id: str | None = None  # the node that reported last
        self.last_at: datetime | None = None
        self.last_event: tuple[str, DetectorEvent] | None = None

    def ingest(
        self, device_id: str, payload: dict[str, Any], now: datetime
    ) -> tuple[CsiBatch | None, list[DetectorEvent]]:
        motion = payload.get("motion")
        rate = payload.get("rate_hz", 10)
        if (
            not isinstance(motion, list)
            or not motion
            or len(motion) > MAX_SAMPLES_PER_MESSAGE
            or not isinstance(rate, int | float)
            or not 0 < rate <= 1000
            or not all(isinstance(m, int | float) and math.isfinite(m) and m >= 0 for m in motion)
        ):
            return None, []
        detector = self.detectors.setdefault(device_id, FallDetector(self.config))
        samples = expand(now, [float(m) for m in motion], float(rate))
        # Late or duplicated messages must not go back in time.
        if detector.samples:
            samples = [s for s in samples if s.t > detector.samples[-1].t]
        events = [e for s in samples if (e := detector.add(s)) is not None]
        self.device_id, self.last_at = device_id, now
        for e in events:
            self.last_event = (device_id, e)
        return CsiBatch(device_id, samples), events

    def online(self, now: datetime) -> bool:
        return self.last_at is not None and now - self.last_at <= STALE_AFTER

    def level(self, now: datetime) -> Level | None:
        if not self.online(now) or self.device_id is None:
            return None
        return self.detectors[self.device_id].level(now)

    def series(self, since: datetime) -> list[CsiSample]:
        if self.device_id is None:
            return []
        return [s for s in self.detectors[self.device_id].samples if s.t >= since]
