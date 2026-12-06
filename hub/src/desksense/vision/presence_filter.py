"""Presence state machine: turns noisy per-frame observations into stable presence.

Majority vote over a sliding window: a new state X is adopted once the observations of the
last `dwell[X]` cover that whole period and at least `majority` of them say X. A few noisy
frames (a shoulder dropping below threshold, a hand in front of the face) no longer reset the
count. Dwell differs per target: leaving the desk must be sustained (leaning out of view for a
few seconds is not a break), while sitting back down can be picked up quickly.
Low-confidence observations vote UNKNOWN. If no observation arrives at all for `stale_after`
(camera unplugged, capture loop stuck) the state drops to UNKNOWN immediately.

`seated_minutes` and break handling stay in `Hub`; this class only decides the label.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from desksense.domain.models import Presence
from desksense.vision.classify import Observation


def _default_dwell() -> dict[Presence, timedelta]:
    return {
        Presence.SITTING: timedelta(seconds=10),
        Presence.STANDING: timedelta(seconds=10),
        Presence.AWAY: timedelta(seconds=60),
        Presence.UNKNOWN: timedelta(seconds=30),
    }


@dataclass(frozen=True, slots=True)
class FilterConfig:
    min_confidence: float = 0.3  # majority voting absorbs the noise of weaker frames
    dwell: dict[Presence, timedelta] = field(default_factory=_default_dwell)
    majority: float = 0.6
    stale_after: timedelta = timedelta(seconds=15)


class PresenceFilter:
    def __init__(self, cfg: FilterConfig | None = None, initial: Presence = Presence.UNKNOWN):
        self.cfg = cfg or FilterConfig()
        self.state = initial
        # The leading alternative (for the debug view) and since when it has been leading.
        self.candidate: Presence | None = None
        self.candidate_since: datetime | None = None
        self._votes: deque[tuple[datetime, Presence]] = deque()
        self._last_obs_at: datetime | None = None

    def update(self, obs: Observation | None, now: datetime) -> Presence:
        """Feed one observation (or None when no frame was available); returns the state."""
        if obs is None:
            if self._last_obs_at is not None and now - self._last_obs_at >= self.cfg.stale_after:
                self._switch(Presence.UNKNOWN)
            return self.state

        self._last_obs_at = now
        label = obs.presence if obs.confidence >= self.cfg.min_confidence else Presence.UNKNOWN
        self._votes.append((now, label))
        horizon = now - max(self.cfg.dwell.values())
        while self._votes and self._votes[0][0] < horizon:
            self._votes.popleft()

        winner, leader = self._tally(now)
        if winner is not None:
            self._switch(winner)
        elif leader != self.candidate:
            self.candidate, self.candidate_since = leader, now if leader else None
        return self.state

    def hold(self, now: datetime) -> Presence:
        """An action (drinking, arms up) distorts the pose: keep the current state, cast no
        vote, but count it as a live observation (not stale)."""
        self._last_obs_at = now
        return self.state

    def _tally(self, now: datetime) -> tuple[Presence | None, Presence | None]:
        """(state to switch to, leading alternative)."""
        oldest = self._votes[0][0]
        best: tuple[float, Presence] | None = None
        for target, dwell in self.cfg.dwell.items():
            if target is self.state:
                continue
            window = [label for at, label in self._votes if at >= now - dwell]
            share = sum(label is target for label in window) / len(window) if window else 0.0
            if now - oldest >= dwell and share >= self.cfg.majority:
                return target, target
            if share > 0.5 and (best is None or share > best[0]):
                best = (share, target)
        return None, best[1] if best else None

    def _switch(self, state: Presence) -> None:
        self.state = state
        self.candidate = self.candidate_since = None
        self._votes.clear()  # a fresh state needs fresh evidence to leave it
