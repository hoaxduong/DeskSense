"""Stateless rule evaluation: Context -> candidate reminders (with reasons).

Arbitration (cooldown, snooze, one-at-a-time, quiet hours) is a separate, stateful
step: see README checklist "Rules engine". Keeping this layer pure makes it trivially
unit-testable and replayable against recorded data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from desksense.domain.models import (
    Context,
    Presence,
    Priority,
    Reminder,
    ReminderKind,
)


@dataclass(frozen=True, slots=True)
class Thresholds:
    """Defaults are starting points; tune per user/room and document in an ADR.

    References: ASHRAE / common IAQ practice treats CO2 > ~1000 ppm as poor ventilation;
    EN 12464-1 recommends ~500 lx for desk work; WHO 2021 PM2.5 24h guideline is 15 ug/m3.
    """

    max_seated_minutes: float = 50
    hydrate_every_minutes: float = 60
    co2_ventilate_ppm: float = 1000
    co2_high_ppm: float = 1500
    pm25_purifier_ugm3: float = 35
    min_lux: float = 300
    hot_c: float = 30
    env_max_age: timedelta = timedelta(minutes=5)


def evaluate(ctx: Context, th: Thresholds | None = None) -> list[Reminder]:
    """Return candidate reminders, highest priority first."""
    th = th or Thresholds()

    # Only nudge a person who is actually at the desk. UNKNOWN => insufficient data => stay quiet.
    if ctx.presence not in (Presence.SITTING, Presence.STANDING):
        return []

    out: list[Reminder] = []
    out += _move(ctx, th)
    out += _hydrate(ctx, th)
    out += _environment(ctx, th)
    return sorted(out, key=lambda r: r.priority, reverse=True)


def _move(ctx: Context, th: Thresholds) -> list[Reminder]:
    if ctx.presence is Presence.SITTING and ctx.seated_minutes >= th.max_seated_minutes:
        return [
            Reminder(
                kind=ReminderKind.MOVE,
                reason=f"Bạn đã ngồi liên tục {ctx.seated_minutes:.0f} phút.",
                priority=Priority.MEDIUM,
                created_at=ctx.now,
            )
        ]
    return []


def _hydrate(ctx: Context, th: Thresholds) -> list[Reminder]:
    since = ctx.last_hydrate_at or ctx.presence_since
    minutes = (ctx.now - since).total_seconds() / 60
    if minutes >= th.hydrate_every_minutes:
        return [
            Reminder(
                kind=ReminderKind.HYDRATE,
                reason=f"Đã {minutes:.0f} phút từ lần uống nước gần nhất.",
                priority=Priority.LOW,
                created_at=ctx.now,
            )
        ]
    return []


def _environment(ctx: Context, th: Thresholds) -> list[Reminder]:
    env = ctx.env
    if env is None or ctx.now - env.measured_at > th.env_max_age:
        return []  # stale/missing sensor data => no environment advice

    out: list[Reminder] = []
    pm_high = env.pm25_ugm3 is not None and env.pm25_ugm3 >= th.pm25_purifier_ugm3

    if pm_high:
        limit = th.pm25_purifier_ugm3
        out.append(
            Reminder(
                kind=ReminderKind.PURIFIER_ON,
                reason=f"PM2.5 đang ở {env.pm25_ugm3:.0f} µg/m³ (ngưỡng {limit:.0f}).",
                priority=Priority.HIGH,
                created_at=ctx.now,
            )
        )

    # Context-aware conflict: if PM2.5 is high (likely polluted outdoor air), do not
    # suggest opening windows; the purifier reminder covers air quality instead.
    if env.co2_ppm is not None and env.co2_ppm >= th.co2_ventilate_ppm and not pm_high:
        high = env.co2_ppm >= th.co2_high_ppm
        out.append(
            Reminder(
                kind=ReminderKind.VENTILATE,
                reason=f"CO₂ đang ở {env.co2_ppm:.0f} ppm (ngưỡng {th.co2_ventilate_ppm:.0f}).",
                priority=Priority.HIGH if high else Priority.MEDIUM,
                created_at=ctx.now,
            )
        )

    if env.temp_c is not None and env.temp_c >= th.hot_c:
        out.append(
            Reminder(
                kind=ReminderKind.COOL_ON,
                reason=f"Phòng đang {env.temp_c:.1f}°C (ngưỡng {th.hot_c:.0f}°C).",
                priority=Priority.MEDIUM,
                created_at=ctx.now,
            )
        )

    if env.lux is not None and env.lux < th.min_lux:
        out.append(
            Reminder(
                kind=ReminderKind.LIGHT_ON,
                reason=f"Ánh sáng bàn chỉ {env.lux:.0f} lux (khuyến nghị ≥ {th.min_lux:.0f}).",
                priority=Priority.LOW,
                created_at=ctx.now,
            )
        )
    return out
