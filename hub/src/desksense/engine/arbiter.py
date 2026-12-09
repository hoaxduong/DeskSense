"""Stateful arbitration: decides which (if any) candidate reminder is active.

Pure logic with an injected clock (`now` arguments): no I/O, no sleeping, fully unit-testable.

Policy:
- At most one active reminder.
- An active reminder is cleared when its condition disappears from the candidates
  (user left the desk, CO2 dropped, ...).
- Responses block the same kind for a while: Done -> done_cooldown, Snooze -> snooze,
  Dismiss -> dismiss_cooldown.
- After any response, no new reminder for `min_gap` (avoid chaining reminders back-to-back).

Persistence stays outside: `drain_changes()` hands over the records touched since the last
call, `snapshot()`/`restore()` carry cooldowns across restarts.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from desksense.domain.models import Reminder, ReminderKind, UserResponse


class ReminderStatus(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    SNOOZED = "snoozed"
    DISMISSED = "dismissed"
    CLEARED = "cleared"  # condition went away before the user answered


_STATUS_FOR: dict[UserResponse, ReminderStatus] = {
    UserResponse.DONE: ReminderStatus.DONE,
    UserResponse.SNOOZE: ReminderStatus.SNOOZED,
    UserResponse.DISMISS: ReminderStatus.DISMISSED,
}


@dataclass(frozen=True, slots=True)
class ArbiterPolicy:
    snooze: timedelta = timedelta(minutes=10)
    done_cooldown: timedelta = timedelta(minutes=30)
    dismiss_cooldown: timedelta = timedelta(minutes=60)
    min_gap: timedelta = timedelta(minutes=2)
    history_size: int = 200


# Demo (virtual room): remind again almost at once; only long enough for the room to
# react after "Đã làm" so the same reminder does not bounce straight back.
DEMO_POLICY = ArbiterPolicy(
    snooze=timedelta(seconds=15),
    done_cooldown=timedelta(seconds=15),
    dismiss_cooldown=timedelta(seconds=15),
    min_gap=timedelta(0),
)


@dataclass(slots=True)
class ReminderRecord:
    reminder: Reminder
    status: ReminderStatus = ReminderStatus.ACTIVE
    resolved_at: datetime | None = None


class ReminderNotActiveError(Exception):
    """The reminder does not exist or was already resolved (idempotency guard)."""


@dataclass
class Arbiter:
    policy: ArbiterPolicy = field(default_factory=ArbiterPolicy)
    active: ReminderRecord | None = None
    _blocked_until: dict[ReminderKind, datetime] = field(default_factory=dict)
    _quiet_until: datetime | None = None
    _history: deque[ReminderRecord] = field(init=False)
    _changed: dict[str, ReminderRecord] = field(init=False, default_factory=dict)

    def __post_init__(self) -> None:
        self._history = deque(maxlen=self.policy.history_size)

    def use_policy(self, policy: ArbiterPolicy) -> None:
        """Switch timing (normal <-> demo). Blocks from the old policy no longer apply."""
        self.policy = policy
        self._blocked_until.clear()
        self._quiet_until = None

    # ---- persistence hooks ---------------------------------------------
    def drain_changes(self) -> list[ReminderRecord]:
        """Records created or resolved since the previous call (to persist)."""
        changed, self._changed = list(self._changed.values()), {}
        return changed

    def snapshot(self) -> dict[str, Any]:
        """Cooldown state as JSON-friendly data."""
        return {
            "blocked_until": {k.value: v.isoformat() for k, v in self._blocked_until.items()},
            "quiet_until": self._quiet_until.isoformat() if self._quiet_until else None,
        }

    def restore(self, history: list[ReminderRecord], snapshot: dict[str, Any] | None) -> None:
        """Load persisted history (newest first, none active) and cooldowns."""
        self._history = deque(history, maxlen=self.policy.history_size)
        if not snapshot:
            return
        for kind, until in (snapshot.get("blocked_until") or {}).items():
            try:
                self._blocked_until[ReminderKind(kind)] = datetime.fromisoformat(until)
            except ValueError:
                continue  # kind removed in a newer version
        quiet = snapshot.get("quiet_until")
        self._quiet_until = datetime.fromisoformat(quiet) if quiet else None

    @property
    def history(self) -> list[ReminderRecord]:
        """Most recent first."""
        return list(self._history)

    def blocked_until(self, kind: ReminderKind) -> datetime | None:
        return self._blocked_until.get(kind)

    def update(self, now: datetime, candidates: list[Reminder]) -> bool:
        """Apply new candidates (highest priority first). Returns True if anything changed."""
        changed = False
        kinds = {c.kind for c in candidates}

        if self.active is not None and self.active.reminder.kind not in kinds:
            self._resolve(ReminderStatus.CLEARED, now)
            changed = True

        quiet = self._quiet_until is not None and now < self._quiet_until
        if self.active is None and not quiet:
            for candidate in candidates:
                until = self._blocked_until.get(candidate.kind)
                if until is None or until <= now:
                    self.active = ReminderRecord(candidate)
                    self._history.appendleft(self.active)
                    self._changed[candidate.id] = self.active
                    changed = True
                    break
        return changed

    def respond(self, reminder_id: str, action: UserResponse, now: datetime) -> ReminderRecord:
        record = self.active
        if record is None or record.reminder.id != reminder_id:
            raise ReminderNotActiveError(reminder_id)
        delay = {
            UserResponse.DONE: self.policy.done_cooldown,
            UserResponse.SNOOZE: self.policy.snooze,
            UserResponse.DISMISS: self.policy.dismiss_cooldown,
        }[action]
        self._blocked_until[record.reminder.kind] = now + delay
        self._quiet_until = now + self.policy.min_gap
        self._resolve(_STATUS_FOR[action], now)
        return record

    def _resolve(self, status: ReminderStatus, now: datetime) -> None:
        assert self.active is not None
        self.active.status = status
        self.active.resolved_at = now
        self._changed[self.active.reminder.id] = self.active
        self.active = None
