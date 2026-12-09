from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from desksense.domain.models import Context, EnvReading, Presence, ReminderKind, UserResponse
from desksense.engine.rules import evaluate

NOW = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)


def ctx(**kw: object) -> Context:
    base: dict[str, object] = {
        "now": NOW,
        "presence": Presence.SITTING,
        "presence_since": NOW - timedelta(minutes=5),
        "last_hydrate_at": NOW - timedelta(minutes=5),
    }
    base.update(kw)
    return Context(**base)  # type: ignore[arg-type]


def env(**kw: object) -> EnvReading:
    return EnvReading(measured_at=NOW, **kw)  # type: ignore[arg-type]


def kinds(c: Context) -> set[ReminderKind]:
    return {r.kind for r in evaluate(c)}


@pytest.mark.parametrize("presence", [Presence.AWAY, Presence.UNKNOWN])
def test_no_reminders_when_not_at_desk_or_unknown(presence: Presence) -> None:
    c = ctx(presence=presence, seated_minutes=120, env=env(co2_ppm=2000, lux=10))
    assert evaluate(c) == []


def test_move_after_long_sitting() -> None:
    assert ReminderKind.MOVE in kinds(ctx(seated_minutes=55))
    assert ReminderKind.MOVE not in kinds(ctx(seated_minutes=55, presence=Presence.STANDING))


def test_hydrate_after_interval() -> None:
    assert ReminderKind.HYDRATE in kinds(ctx(last_hydrate_at=NOW - timedelta(minutes=61)))


def test_ventilate_on_high_co2() -> None:
    assert kinds(ctx(env=env(co2_ppm=1200))) == {ReminderKind.VENTILATE}


def test_high_pm25_prefers_purifier_over_ventilation() -> None:
    assert kinds(ctx(env=env(co2_ppm=1200, pm25_ugm3=60))) == {ReminderKind.PURIFIER_ON}


def test_low_light() -> None:
    assert kinds(ctx(env=env(lux=120))) == {ReminderKind.LIGHT_ON}


def test_hot_room_suggests_cooling() -> None:
    assert kinds(ctx(env=env(temp_c=31.2, lux=500))) == {ReminderKind.COOL_ON}
    assert kinds(ctx(env=env(temp_c=28.0, lux=500))) == set()


def test_stale_env_is_ignored() -> None:
    stale = EnvReading(measured_at=NOW - timedelta(minutes=30), co2_ppm=2000)
    assert evaluate(ctx(env=stale)) == []


def test_every_reminder_has_reason_and_three_actions() -> None:
    reminders = evaluate(ctx(seated_minutes=60, env=env(co2_ppm=1600, lux=100)))
    assert reminders
    assert reminders[0].kind is ReminderKind.VENTILATE  # HIGH priority first
    for r in reminders:
        assert r.reason
        assert r.actions == (UserResponse.DONE, UserResponse.SNOOZE, UserResponse.DISMISS)
