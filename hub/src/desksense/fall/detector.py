"""WiFall-style fall detection on WiFi channel state information (CSI). Pure: no I/O.

A WiFi sensing node (an ESP32 in CSI mode, or the virtual room) reports a *motion* value
several times a second: the variance of the CSI amplitude across subcarriers over a short
window. A still room is near zero, a person breathing adds a little, typing a bit more,
walking a lot. WiFall (Wang et al., 2014) observed that a fall is a short, sharp burst far
above normal activity followed by a stillness that lasts: the person is on the floor.

So a fall here is:

1. an **anomaly**: a sample at or above `peak` (normal activity stays well below);
2. with a **sharp rise**: a second earlier the mean motion was under `rise_ratio` of the peak
   (sitting down hard builds up; a fall jumps far above even walking);
3. followed by **stillness**: after a short settle, the mean motion over `still_for`
   stays under `still` (dropping a bag also spikes, but the person keeps moving).

An anomaly that fails 2 or 3 is reported as rejected, so the dashboard can show why a loud
event was not taken for a fall.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

Level = Literal["none", "still", "light", "active"]


@dataclass(frozen=True, slots=True)
class FallConfig:
    peak: float = 5.0  # anomaly threshold (walking ≈ 2-3, typing < 1.2)
    rise_ratio: float = 0.4  # mean motion 1 s before the peak: below this share of it
    settle_s: float = 1.0  # after the impact, before stillness is measured
    still_for_s: float = 4.0
    still: float = 0.35  # lying still: breathing only
    # Activity level from the mean of the last 2 s
    none_below: float = 0.1
    light_from: float = 0.35
    active_from: float = 1.5
    keep_s: float = 120.0  # history kept for the dashboard chart


@dataclass(frozen=True, slots=True)
class CsiSample:
    t: datetime
    motion: float


@dataclass(frozen=True, slots=True)
class DetectorEvent:
    kind: Literal["fall", "rejected"]
    at: datetime  # time of the peak
    peak: float
    still_mean: float | None  # mean motion over the stillness window, if measured
    confidence: float  # 0..1, falls only
    reason: str  # human-readable, shown on the dashboard


class FallDetector:
    """One per WiFi sensing device. Feed samples in time order with `add`."""

    def __init__(self, config: FallConfig | None = None) -> None:
        self.config = config or FallConfig()
        self.samples: deque[CsiSample] = deque()
        self._candidate: CsiSample | None = None  # peak waiting for its stillness window

    def add(self, sample: CsiSample) -> DetectorEvent | None:
        c = self.config
        self.samples.append(sample)
        cutoff = sample.t - timedelta(seconds=c.keep_s)
        while self.samples and self.samples[0].t < cutoff:
            self.samples.popleft()

        cand = self._candidate
        if cand is not None:
            if sample.motion > cand.motion and sample.t - cand.t <= timedelta(seconds=c.settle_s):
                self._candidate = sample  # still climbing: the real peak is later
                return None
            if sample.t - cand.t >= timedelta(seconds=c.settle_s + c.still_for_s):
                self._candidate = None
                return self._judge(cand)
            return None

        if sample.motion >= c.peak:
            self._candidate = sample
        return None

    def _window(self, start: datetime, end: datetime) -> list[float]:
        return [s.motion for s in self.samples if start <= s.t <= end]

    def _judge(self, peak: CsiSample) -> DetectorEvent:
        c = self.config
        before = self._window(peak.t - timedelta(seconds=1.6), peak.t - timedelta(seconds=0.9))
        lead = sum(before) / len(before) if before else 0.0
        start = peak.t + timedelta(seconds=c.settle_s)
        after = self._window(start, start + timedelta(seconds=c.still_for_s))
        still_mean = sum(after) / len(after) if after else None

        if lead >= c.rise_ratio * peak.motion:
            return DetectorEvent(
                "rejected",
                peak.t,
                peak.motion,
                still_mean,
                0.0,
                "Chuyển động mạnh nhưng tăng dần, giống ngồi xuống hay vận động hơn là ngã",
            )
        if still_mean is None or still_mean >= c.still:
            return DetectorEvent(
                "rejected",
                peak.t,
                peak.motion,
                still_mean,
                0.0,
                "Có va chạm mạnh nhưng sau đó vẫn cử động bình thường, không phải ngã",
            )
        strength = min(1.0, (peak.motion - c.peak) / c.peak)
        stillness = 1.0 - still_mean / c.still
        confidence = round(min(0.99, 0.55 + 0.25 * strength + 0.2 * stillness), 2)
        return DetectorEvent(
            "fall",
            peak.t,
            peak.motion,
            still_mean,
            confidence,
            "Dao động sóng WiFi tăng vọt đột ngột rồi im lặng kéo dài: dấu hiệu ngã",
        )

    def level(self, now: datetime) -> Level:
        c = self.config
        recent = self._window(now - timedelta(seconds=2), now)
        if not recent:
            return "none"
        mean = sum(recent) / len(recent)
        if mean < c.none_below:
            return "none"
        if mean < c.light_from:
            return "still"
        if mean < c.active_from:
            return "light"
        return "active"


def expand(received_at: datetime, motion: list[float], rate_hz: float) -> list[CsiSample]:
    """A CSI message carries the last `len(motion)` samples, the newest at `received_at`."""
    n = len(motion)
    step = 1.0 / rate_hz
    return [
        CsiSample(received_at - timedelta(seconds=(n - 1 - i) * step), float(m))
        for i, m in enumerate(motion)
    ]
