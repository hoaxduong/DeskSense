"""Demo autopilot: random events in the virtual room, so a demo runs by itself.

Only while the hub uses the virtual room (sensor source "sim") and `hub.demo_auto` is on.
Every 45-90 s (first one sooner) it picks a weighted random event: a stuffy meeting, smoke,
a heatwave, a dark sky, sitting too long, a thirsty spell, standing up, a short walk... When a
reminder is left unanswered for a while, the "virtual person" deals with it: switches the
suggested appliance on, drinks, stretches. Occasionally the room goes back to normal.

Rarely the person falls (or just drops something, which must not raise an alert). During a
fall alert nothing else happens: sometimes the person answers "Tôi ổn" before the countdown
ends; otherwise the relatives are alerted, one of them acknowledges and later resolves it.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Callable
from datetime import datetime, timedelta

from desksense.api.devices import DeviceCommands, actuate_simulated, suggest, switch_on
from desksense.domain.models import Presence, ReminderKind, UserResponse
from desksense.engine.arbiter import ReminderNotActiveError, ReminderRecord
from desksense.fall.alert import (
    FallAction,
    FallActionNotAllowedError,
    FallAlert,
    FallAlertNotActiveError,
    FallStatus,
)
from desksense.service import Hub

log = logging.getLogger(__name__)

# name -> weight
EVENTS: dict[str, int] = {
    "stuffy": 3,
    "smoky": 3,
    "dark": 2,
    "hot": 3,
    "sit_long": 3,
    "thirsty": 3,
    "stand": 2,
    "away": 2,
    "drink": 1,
    "reset": 2,
    "fall": 1,
    "drop": 1,
}
ROOM_SCENARIOS = {"stuffy", "smoky", "dark", "hot", "reset", "fall", "drop"}
# Need someone in the room.
PRESENT_ONLY = {"stand", "away", "sit_long", "drink", "fall", "drop"}


class Autopilot:
    def __init__(  # noqa: PLR0913
        self,
        hub: Hub,
        commands: DeviceCommands,
        rng: random.Random | None = None,
        *,
        first_after: tuple[float, float] = (10, 20),
        gap: tuple[float, float] = (45, 90),
        resolve_after: float = 30,
    ) -> None:
        self.hub = hub
        self.commands = commands
        self.rng = rng or random.Random()
        self.first_after = first_after
        self.gap = gap
        self.resolve_after = timedelta(seconds=resolve_after)
        self.next_at: datetime | None = None
        self.followups: list[tuple[datetime, Callable[[], None]]] = []
        # Per fall alert: (seconds until the person says "Tôi ổn" or None, ack after, resolve after)
        self.fall_plans: dict[str, tuple[float | None, float, float]] = {}

    def _later(self, now: datetime, seconds: tuple[float, float]) -> datetime:
        return now + timedelta(seconds=self.rng.uniform(*seconds))

    def step(self) -> str | None:
        """Advance once (call every ~2 s). Returns what happened, for logs and tests."""
        hub, now = self.hub, self.hub.clock()
        if hub.env.source != "sim" or not hub.demo_auto:
            self.next_at = None
            self.followups.clear()
            return None

        fall = hub.fall.active
        if fall is not None:
            return self._handle_fall(fall, now)

        for item in [f for f in self.followups if f[0] <= now]:
            self.followups.remove(item)
            item[1]()

        active = hub.arbiter.active
        if active is not None:
            if now - active.reminder.created_at >= self.resolve_after:
                return self._resolve(active)
            return None

        if self.next_at is None:
            self.next_at = self._later(now, self.first_after)
        if now < self.next_at:
            return None

        name = self._pick()
        self._fire(name, now)
        self.next_at = self._later(now, self.gap)
        return name

    def _pick(self) -> str:
        sitting = self.hub.presence is Presence.SITTING
        options = {k: w for k, w in EVENTS.items() if sitting or k not in PRESENT_ONLY}
        names = list(options)
        return self.rng.choices(names, weights=[options[n] for n in names])[0]

    def _fire(self, name: str, now: datetime) -> None:
        hub = self.hub
        log.info("Autopilot event: %s", name)
        hub.note_demo_event(name)
        if name in ROOM_SCENARIOS:
            room = self._room()
            if room is not None:
                self.commands.send(room, "sim_scenario", {"name": name})
            if name == "reset":
                hub.demo("reset")
        elif name in ("sit_long", "thirsty", "drink"):
            hub.demo(name)  # type: ignore[arg-type]
        elif name in ("stand", "away"):
            hub.set_presence(Presence.STANDING if name == "stand" else Presence.AWAY)
            back = (12.0, 20.0) if name == "stand" else (20.0, 35.0)
            self.followups.append((self._later(now, back), self._sit_back_down))

    def _handle_fall(self, alert: FallAlert, now: datetime) -> str | None:
        """The virtual person (or relative) answers the alert after a while."""
        plan = self.fall_plans.get(alert.id)
        if plan is None:
            self_ok = self.rng.uniform(8, 18) if self.rng.random() < 0.3 else None
            plan = (self_ok, self.rng.uniform(10, 20), self.rng.uniform(15, 25))
            self.fall_plans = {alert.id: plan}
        self_ok, ack_after, resolve_after = plan

        def waited(start: datetime | None) -> float:
            return -1.0 if start is None else (now - start).total_seconds()

        st = alert.status
        action: FallAction | None = None
        if (
            st is FallStatus.CHECKING
            and self_ok is not None
            and waited(alert.detected_at) >= self_ok
        ):
            action = FallAction.OK
        elif st is FallStatus.ALERTING and waited(alert.alerted_at) >= ack_after:
            action = FallAction.ACKNOWLEDGE
        elif st is FallStatus.ACKNOWLEDGED and waited(alert.acknowledged_at) >= resolve_after:
            action = FallAction.RESOLVE
        if action is None:
            return None
        try:
            self.hub.respond_fall(alert.id, action)
        except (FallAlertNotActiveError, FallActionNotAllowedError):
            return None
        log.info("Autopilot fall alert: %s", action)
        self.next_at = self._later(now, self.gap)  # breathe before the next event
        return f"fall_{action.value}"

    def _sit_back_down(self) -> None:
        if self.hub.presence in (Presence.STANDING, Presence.AWAY):
            self.hub.set_presence(Presence.SITTING)

    def _resolve(self, record: ReminderRecord) -> str:
        """The virtual person finally does what the reminder asked."""
        hub, kind = self.hub, record.reminder.kind
        log.info("Autopilot resolves: %s", kind)
        if kind is ReminderKind.HYDRATE:
            hub.demo("drink")
        elif kind is ReminderKind.MOVE:
            hub.demo("stretch")
        else:
            suggestion = suggest(hub, kind)
            try:
                hub.respond(record.reminder.id, UserResponse.DONE)
            except ReminderNotActiveError:
                return "resolve"
            if suggestion is not None:
                switch_on(self.commands, suggestion)
            else:
                actuate_simulated(hub, self.commands, kind)
        return "resolve"

    def _room(self) -> str | None:
        for d in self.hub.env.devices.values():
            if d.simulated and d.state == "online":
                return d.device_id
        return None

    async def run(self, interval_s: float = 2.0) -> None:
        while True:
            await asyncio.sleep(interval_s)
            try:
                self.step()
            except Exception:  # a demo hiccup must never take the hub down
                log.exception("Autopilot step failed")
