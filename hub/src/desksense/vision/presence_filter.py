"""Presence state machine: turns noisy per-frame observations into stable presence.

A new state is adopted only after it has been observed continuously for its dwell time
(debounce). Dwell differs per target: leaving the desk must be sustained (leaning out of view
for a few seconds is not a break), while sitting back down can be picked up quickly.
Low-confidence observations count as UNKNOWN, and if no observation arrives at all for
`stale_after` (camera unplugged, capture loop stuck) the state drops to UNKNOWN immediately.

`seated_minutes` and break handling stay in `Hub`; this class only decides the label.
"""

from __future__ import annotations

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
    min_confidence: float = 0.5
    dwell: dict[Presence, timedelta] = field(default_factory=_default_dwell)
    stale_after: timedelta = timedelta(seconds=15)


class PresenceFilter:
    def __init__(self, cfg: FilterConfig | None = None, initial: Presence = Presence.UNKNOWN):
        self.cfg = cfg or FilterConfig()
        self.state = initial
        self.candidate: Presence | None = None
        self.candidate_since: datetime | None = None
        self._last_obs_at: datetime | None = None

    def update(self, obs: Observation | None, now: datetime) -> Presence:
        """Feed one observation (or None when no frame was available); returns the state."""
        if obs is None:
            if self._last_obs_at is not None and now - self._last_obs_at >= self.cfg.stale_after:
                self._switch(Presence.UNKNOWN)
            return self.state

        self._last_obs_at = now
        label = obs.presence if obs.confidence >= self.cfg.min_confidence else Presence.UNKNOWN

        if label is self.state:
            self.candidate = self.candidate_since = None
        elif label is not self.candidate:
            self.candidate, self.candidate_since = label, now
        if (
            self.candidate is not None
            and self.candidate_since is not None
            and now - self.candidate_since >= self.cfg.dwell[self.candidate]
        ):
            self._switch(self.candidate)
        return self.state

    def _switch(self, state: Presence) -> None:
        self.state = state
        self.candidate = self.candidate_since = None
