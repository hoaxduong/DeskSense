"""Core domain types. Pure stdlib: no I/O, no third-party deps.

These types are the contract between vision, sensors, the rules engine and the web dashboard.
The hub is the single source of truth (ADR 0006).
Keep them stable; version the MQTT payloads (docs/mqtt-topics.md) when they change.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum


class Presence(StrEnum):
    """Output of on-device vision. UNKNOWN = not enough evidence (low confidence,
    camera blocked, too dark, ...). The engine must never guess on UNKNOWN."""

    SITTING = "sitting"
    STANDING = "standing"
    AWAY = "away"
    UNKNOWN = "unknown"


class ReminderKind(StrEnum):
    MOVE = "move"  # nghỉ vận động
    HYDRATE = "hydrate"  # uống nước
    LIGHT_ON = "light_on"  # bật đèn
    VENTILATE = "ventilate"  # thông gió
    PURIFIER_ON = "purifier_on"  # bật máy lọc không khí
    COOL_ON = "cool_on"  # bật điều hoà


class Priority(IntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3


class UserResponse(StrEnum):
    DONE = "done"  # Đã làm
    SNOOZE = "snooze"  # Nhắc sau
    DISMISS = "dismiss"  # Bỏ qua


@dataclass(frozen=True, slots=True)
class EnvReading:
    """Aggregated (smoothed) environment snapshot from the ESP32. None = sensor missing/invalid."""

    measured_at: datetime
    co2_ppm: float | None = None
    pm25_ugm3: float | None = None
    lux: float | None = None
    temp_c: float | None = None


@dataclass(frozen=True, slots=True)
class Context:
    """Everything the engine needs to decide, at one instant."""

    now: datetime
    presence: Presence
    presence_since: datetime  # when the current presence state started
    env: EnvReading | None = None
    seated_minutes: float = 0.0  # continuous sitting time (breaks reset it)
    last_hydrate_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Reminder:
    kind: ReminderKind
    reason: str  # human-readable "why", shown on the dashboard
    priority: Priority
    created_at: datetime
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    # Every reminder offers exactly these three choices.
    actions: tuple[UserResponse, ...] = (
        UserResponse.DONE,
        UserResponse.SNOOZE,
        UserResponse.DISMISS,
    )
