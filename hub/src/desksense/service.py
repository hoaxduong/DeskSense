"""The hub: single source of truth (ADR 0006).

Owns presence, environment, the arbiter and fan-out of change events to SSE subscribers.
All mutation happens on the asyncio event loop (MQTT messages are marshalled onto it).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from desksense.domain.models import Context, Presence, ReminderKind, UserResponse
from desksense.engine.arbiter import Arbiter, ReminderRecord
from desksense.engine.rules import Thresholds, evaluate
from desksense.sensors.aggregator import EnvAggregator, TelemetrySample

log = logging.getLogger(__name__)

AT_DESK = (Presence.SITTING, Presence.STANDING)

Clock = Callable[[], datetime]


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class HubEvent:
    kind: Literal["state", "telemetry"]
    sample: TelemetrySample | None = None


class Hub:
    def __init__(
        self,
        thresholds: Thresholds | None = None,
        arbiter: Arbiter | None = None,
        clock: Clock = utcnow,
    ) -> None:
        self.clock = clock
        self.thresholds = thresholds or Thresholds()
        self.arbiter = arbiter or Arbiter()
        self.env = EnvAggregator(max_age=self.thresholds.env_max_age)

        now = clock()
        self.presence = Presence.UNKNOWN
        self.presence_since = now
        self.presence_source = "manual"  # until on-device vision is implemented
        self.at_desk_since: datetime | None = None
        self.seated_since: datetime | None = None
        self.last_hydrate_at: datetime | None = None

        self._subscribers: set[asyncio.Queue[HubEvent]] = set()

    # ---- derived values -------------------------------------------------
    def seated_minutes(self, now: datetime) -> float:
        if self.presence is not Presence.SITTING or self.seated_since is None:
            return 0.0
        return (now - self.seated_since).total_seconds() / 60

    def minutes_since_hydrate(self, now: datetime) -> float | None:
        ref = self.last_hydrate_at or self.at_desk_since
        return None if ref is None else (now - ref).total_seconds() / 60

    def context(self, now: datetime) -> Context:
        return Context(
            now=now,
            presence=self.presence,
            presence_since=self.at_desk_since or self.presence_since,
            env=self.env.reading(),
            seated_minutes=self.seated_minutes(now),
            last_hydrate_at=self.last_hydrate_at,
        )

    # ---- inputs ----------------------------------------------------------
    def set_presence(self, presence: Presence, source: str = "manual") -> None:
        now = self.clock()
        self.presence_source = source
        if presence is self.presence:
            return
        was_at_desk = self.presence in AT_DESK
        self.presence, self.presence_since = presence, now

        if presence in AT_DESK and not was_at_desk:
            self.at_desk_since = now
        elif presence not in AT_DESK:
            self.at_desk_since = None

        if presence is Presence.SITTING:
            self.seated_since = self.seated_since or now
        else:
            self.seated_since = None  # standing up / leaving counts as a break
        self.tick()
        self._publish(HubEvent("state"))

    def on_mqtt(self, device_id: str, kind: str, payload: dict[str, Any]) -> None:
        now = self.clock()
        if kind == "telemetry":
            sample = self.env.ingest_telemetry(device_id, payload, now)
            self._publish(HubEvent("telemetry", sample))
            self.tick()
            self._publish(HubEvent("state"))
        elif kind == "status":
            self.env.ingest_status(device_id, payload, now)
            self._publish(HubEvent("state"))

    def respond(self, reminder_id: str, action: UserResponse) -> ReminderRecord:
        now = self.clock()
        record = self.arbiter.respond(reminder_id, action, now)
        if action is UserResponse.DONE:
            if record.reminder.kind is ReminderKind.HYDRATE:
                self.last_hydrate_at = now
            elif record.reminder.kind is ReminderKind.MOVE and self.presence is Presence.SITTING:
                self.seated_since = now
        self.tick()
        self._publish(HubEvent("state"))
        return record

    def tick(self) -> bool:
        """Re-evaluate rules; returns True if the active reminder changed."""
        now = self.clock()
        changed = self.arbiter.update(now, evaluate(self.context(now), self.thresholds))
        if changed:
            active = self.arbiter.active
            log.info("Active reminder: %s", active.reminder.kind if active else None)
        return changed

    async def run(self, interval_s: float) -> None:
        """Periodic re-evaluation (time-based rules: sitting, hydration, staleness)."""
        while True:
            await asyncio.sleep(interval_s)
            self.tick()
            self._publish(HubEvent("state"))

    # ---- fan-out ---------------------------------------------------------
    def subscribe(self) -> asyncio.Queue[HubEvent]:
        queue: asyncio.Queue[HubEvent] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[HubEvent]) -> None:
        self._subscribers.discard(queue)

    def _publish(self, event: HubEvent) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Slow client: drop its backlog and send a fresh snapshot instead
                # (a "state" event fully supersedes everything before it).
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(HubEvent("state"))
