from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from desksense.domain.models import Priority, Reminder, ReminderKind, UserResponse
from desksense.engine.arbiter import Arbiter, ReminderNotActiveError, ReminderStatus

T0 = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def rem(kind: ReminderKind, prio: Priority = Priority.MEDIUM) -> Reminder:
    return Reminder(kind=kind, reason="r", priority=prio, created_at=T0)


def test_activates_highest_candidate_only_one_at_a_time() -> None:
    a = Arbiter()
    assert a.update(T0, [rem(ReminderKind.VENTILATE, Priority.HIGH), rem(ReminderKind.MOVE)])
    assert a.active is not None
    assert a.active.reminder.kind is ReminderKind.VENTILATE
    assert not a.update(T0, [rem(ReminderKind.VENTILATE, Priority.HIGH), rem(ReminderKind.MOVE)])


def test_cleared_when_condition_disappears() -> None:
    a = Arbiter()
    a.update(T0, [rem(ReminderKind.VENTILATE)])
    first = a.active
    assert a.update(T0, [])
    assert a.active is None
    assert first is not None
    assert first.status is ReminderStatus.CLEARED


@pytest.mark.parametrize(
    ("action", "status", "blocked_for"),
    [
        (UserResponse.DONE, ReminderStatus.DONE, timedelta(minutes=30)),
        (UserResponse.SNOOZE, ReminderStatus.SNOOZED, timedelta(minutes=10)),
        (UserResponse.DISMISS, ReminderStatus.DISMISSED, timedelta(minutes=60)),
    ],
)
def test_response_blocks_kind(
    action: UserResponse, status: ReminderStatus, blocked_for: timedelta
) -> None:
    a = Arbiter()
    a.update(T0, [rem(ReminderKind.MOVE)])
    assert a.active is not None
    record = a.respond(a.active.reminder.id, action, T0)
    assert record.status is status

    a.update(T0 + blocked_for - timedelta(seconds=1), [rem(ReminderKind.MOVE)])
    assert a.active is None
    a.update(T0 + blocked_for, [rem(ReminderKind.MOVE)])
    assert a.active is not None


def test_min_gap_then_next_candidate_goes_through() -> None:
    a = Arbiter()
    a.update(T0, [rem(ReminderKind.MOVE)])
    assert a.active is not None
    a.respond(a.active.reminder.id, UserResponse.DISMISS, T0)
    both = [rem(ReminderKind.MOVE), rem(ReminderKind.HYDRATE, Priority.LOW)]
    a.update(T0 + timedelta(minutes=1), both)
    assert a.active is None  # within min_gap: no back-to-back reminders
    a.update(T0 + timedelta(minutes=2), both)
    assert a.active is not None
    assert a.active.reminder.kind is ReminderKind.HYDRATE


def test_respond_is_idempotent_guarded() -> None:
    a = Arbiter()
    a.update(T0, [rem(ReminderKind.MOVE)])
    assert a.active is not None
    rid = a.active.reminder.id
    a.respond(rid, UserResponse.DONE, T0)
    with pytest.raises(ReminderNotActiveError):
        a.respond(rid, UserResponse.DONE, T0)
    assert [r.status for r in a.history] == [ReminderStatus.DONE]
