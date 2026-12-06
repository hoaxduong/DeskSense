"""Stateful arbitration: decides which (if any) candidate reminder is active.

Pure logic with an injected clock (`now` arguments): no I/O, no sleeping, fully unit-testable.

Policy:
- At most one active reminder.
- An active reminder is cleared when its condition disappears from the candidates
  (user left the desk, CO2 dropped, ...).
- Responses block the same kind for a while: Done -> done_cooldown, Snooze -> snooze,
  Dismiss -> dismiss_cooldown.
- After any response, no new reminder for `min_gap` (avoid chaining reminders back-to-back).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum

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

    def __post_init__(self) -> None:
        self._history = deque(maxlen=self.policy.history_size)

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
        self.active = None
