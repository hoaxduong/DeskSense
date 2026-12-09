"""Simulated WiFi sensing: the CSI motion a router <-> ESP32 link would see in the room.

`motion` is the variance of CSI amplitude across subcarriers over a short window: how much the
people in the room disturb the multipath. Rough levels (same scale the hub's detector uses):

    empty room       ≈ 0.05    (furniture does not move)
    lying still      ≈ 0.15    (breathing only)
    sitting, typing  ≈ 0.4-1.0
    walking around   ≈ 2-3.3
    fall             peak 9-12 within ~0.3 s, then lying still
    dropped bag      one spike ≈ 5.5-6.5, typing goes on

Scenarios (`sim_scenario` command): `fall`, `drop`, `get_up`; `reset` also gets up.

`fall` is a little story, phase by phase (the 3D room plays the same phases, reported in the
status as `person` / `person_at`): stand up, walk toward the door, trip and fall, then lie on
the floor until the alert is over (`get_up`).
"""

from __future__ import annotations

import math
import random
from typing import Literal

Activity = Literal["away", "sitting", "standing", "unknown"]

# (phase, seconds); after the last one the person is "fallen".
FALL_STORY: tuple[tuple[str, float], ...] = (
    ("stand_up", 1.5),
    ("walk", 3.0),  # toward the door
    ("falling", 1.4),  # losing balance 0.45 s, impact 0.3 s, settling
)
FALLEN = "fallen"
DROP_LENGTH_S = 0.35
SCENARIOS = ("fall", "drop", "get_up")


class CsiModel:
    def __init__(self, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self._fall: tuple[float, float] | None = None  # (start t, impact peak)
        self._drop: tuple[float, float] | None = None

    def apply(self, name: str, t: float) -> bool:
        if name == "fall" and self._fall is None:
            self._fall = (t, self.rng.uniform(9.0, 12.0))
        elif name == "drop" and self._fall is None:
            self._drop = (t, self.rng.uniform(5.5, 6.5))
        elif name in ("get_up", "reset"):
            self._fall = self._drop = None
        else:
            return False
        return True

    def phase(self, t: float) -> tuple[str, float] | None:
        """The fall story's phase at `t` and when it started, or None outside the story."""
        if self._fall is None or t < self._fall[0]:
            return None
        start = self._fall[0]
        for name, length in FALL_STORY:
            if t < start + length:
                return name, start
            start += length
        return FALLEN, start

    @property
    def fallen(self) -> bool:
        return self._fall is not None

    def _base(self, t: float, activity: Activity) -> float:
        g = self.rng.gauss
        if activity == "sitting":
            burst = 0.35 * max(0.0, math.sin(t * 0.9)) ** 4  # occasional reach for the mouse
            return 0.5 + burst + abs(g(0, 0.12))
        if activity == "standing":
            return self._walking(t)
        if activity == "unknown":
            return 0.3 + abs(g(0, 0.1))
        return 0.05 + abs(g(0, 0.015))

    def _walking(self, t: float) -> float:
        return 2.2 + 0.6 * math.sin(2 * math.pi * 0.9 * t) + abs(self.rng.gauss(0, 0.2))

    def _story(self, name: str, dt: float, t: float, peak: float) -> float:
        g = self.rng.gauss
        if name == "stand_up":
            return 1.0 + 1.2 * dt / 1.5 + abs(g(0, 0.2))
        if name == "walk":
            return self._walking(t)
        lying = 0.15 + 0.04 * math.sin(2 * math.pi * 0.25 * t) + abs(g(0, 0.02))
        return self._falling(dt, peak, lying) if name == "falling" else lying

    def _falling(self, dt: float, peak: float, lying: float) -> float:
        if dt < 0.45:  # losing balance
            return 2.4 + 1.2 * dt / 0.45 + abs(self.rng.gauss(0, 0.3))
        if dt < 0.75:  # impact
            return peak * math.sin(math.pi * (dt - 0.45) / 0.3) + 1.5
        return max(lying, 1.5 * math.exp(-(dt - 0.75) * 5))  # settling on the floor

    def sample(self, t: float, activity: Activity) -> float:
        phase = self.phase(t)
        if phase is not None and self._fall is not None:
            name, start = phase
            return round(max(0.0, self._story(name, t - start, t, self._fall[1])), 3)
        base = self._base(t, activity)
        if self._drop is not None:
            start, peak = self._drop
            dt = t - start
            if dt >= DROP_LENGTH_S:
                self._drop = None
            elif dt >= 0:
                base += peak * math.sin(math.pi * dt / DROP_LENGTH_S)
        return round(max(0.0, base), 3)
