"""HTTP/SSE contract for the web dashboard (published as OpenAPI at /api/openapi.json)."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from desksense.api.devices import Suggestion, suggest
from desksense.domain.models import Presence, Priority, ReminderKind, UserResponse
from desksense.engine.arbiter import ReminderRecord, ReminderStatus
from desksense.sensors.aggregator import DeviceInfo, SensorSource, TelemetrySample
from desksense.service import DemoScenario, Hub
from desksense.vision.actions import ActionKind


class PresenceOut(BaseModel):
    state: Presence
    since: datetime
    source: str
    seated_minutes: float
    minutes_since_hydrate: float | None


class EnvOut(BaseModel):
    measured_at: datetime | None
    stale: bool
    co2_ppm: float | None
    pm25_ugm3: float | None
    lux: float | None
    temp_c: float | None
    rh: float | None


class ReminderOut(BaseModel):
    id: str
    kind: ReminderKind
    reason: str
    priority: Priority
    created_at: datetime
    status: ReminderStatus
    resolved_at: datetime | None
    actions: list[UserResponse]
    # Only on the active reminder: a connected appliance that would fix it.
    suggestion: Suggestion | None = None


class DeviceOut(BaseModel):
    device_id: str
    state: str
    fw: str | None
    rssi: int | None
    sensors: dict[str, str]
    last_seen: datetime | None
    simulated: bool
    actuators: dict[str, bool]


class ThresholdsOut(BaseModel):
    max_seated_minutes: float
    hydrate_every_minutes: float
    co2_ventilate_ppm: float
    co2_high_ppm: float
    pm25_purifier_ugm3: float
    hot_c: float
    min_lux: float


class ActionOut(BaseModel):
    """Latest camera-detected action and what the hub did with it."""

    kind: ActionKind
    at: datetime
    confidence: float
    confirmed: ReminderKind | None  # reminder auto-confirmed as "Đã làm"
    counted: bool


class StateOut(BaseModel):
    server_time: datetime
    presence: PresenceOut
    env: EnvOut
    active_reminder: ReminderOut | None
    devices: list[DeviceOut]
    thresholds: ThresholdsOut
    last_action: ActionOut | None
    # "real" = physical sensors, "sim" = virtual room (demo mode)
    sensor_source: SensorSource
    # Demo autopilot: random events while in sim mode; the latest one, if any.
    demo_auto: bool
    demo_event: DemoEventOut | None
    # Auto devices: the hub switches the matching appliance on without asking.
    auto_devices: bool
    auto_action: AutoActionOut | None


class TelemetryPoint(BaseModel):
    t: datetime
    device_id: str
    co2_ppm: float | None
    pm25_ugm3: float | None
    lux: float | None
    temp_c: float | None
    rh: float | None


class ResponseIn(BaseModel):
    action: UserResponse
    # With "done": also switch on the suggested appliance.
    use_suggestion: bool = False


class DemoEventOut(BaseModel):
    name: str
    at: datetime


class AutoActionOut(BaseModel):
    device_id: str
    actuator: str
    kind: ReminderKind
    at: datetime


class AutoDevicesIn(BaseModel):
    on: bool


class DemoAutoIn(BaseModel):
    on: bool


class DemoIn(BaseModel):
    scenario: DemoScenario


class SensorSourceIn(BaseModel):
    source: SensorSource


class PresenceIn(BaseModel):
    state: Presence


# ---- mappers ----------------------------------------------------------------
def reminder_out(r: ReminderRecord) -> ReminderOut:
    return ReminderOut(
        id=r.reminder.id,
        kind=r.reminder.kind,
        reason=r.reminder.reason,
        priority=r.reminder.priority,
        created_at=r.reminder.created_at,
        status=r.status,
        resolved_at=r.resolved_at,
        actions=list(r.reminder.actions),
    )


def active_reminder_out(hub: Hub) -> ReminderOut | None:
    active = hub.arbiter.active
    if active is None:
        return None
    out = reminder_out(active)
    out.suggestion = suggest(hub, active.reminder.kind)
    return out


def device_out(d: DeviceInfo) -> DeviceOut:
    return DeviceOut(
        device_id=d.device_id,
        state=d.state,
        fw=d.fw,
        rssi=d.rssi,
        sensors=d.sensors,
        last_seen=d.last_seen,
        simulated=d.simulated,
        actuators=d.actuators,
    )


def telemetry_point(s: TelemetrySample) -> TelemetryPoint:
    return TelemetryPoint(
        t=s.received_at,
        device_id=s.device_id,
        co2_ppm=s.co2_ppm,
        pm25_ugm3=s.pm25_ugm3,
        lux=s.lux,
        temp_c=s.temp_c,
        rh=s.rh,
    )


def state_out(hub: Hub) -> StateOut:
    now = hub.clock()
    latest = hub.env.latest()
    th = hub.thresholds
    return StateOut(
        server_time=now,
        presence=PresenceOut(
            state=hub.presence,
            since=hub.presence_since,
            source=hub.presence_source,
            seated_minutes=round(hub.seated_minutes(now), 1),
            minutes_since_hydrate=(
                None if (m := hub.minutes_since_hydrate(now)) is None else round(m, 1)
            ),
        ),
        env=EnvOut(
            measured_at=latest.received_at if latest else None,
            stale=hub.env.is_stale(now),
            co2_ppm=latest.co2_ppm if latest else None,
            pm25_ugm3=latest.pm25_ugm3 if latest else None,
            lux=latest.lux if latest else None,
            temp_c=latest.temp_c if latest else None,
            rh=latest.rh if latest else None,
        ),
        active_reminder=active_reminder_out(hub),
        devices=[device_out(d) for d in hub.env.devices.values()],
        thresholds=ThresholdsOut(
            max_seated_minutes=th.max_seated_minutes,
            hydrate_every_minutes=th.hydrate_every_minutes,
            co2_ventilate_ppm=th.co2_ventilate_ppm,
            co2_high_ppm=th.co2_high_ppm,
            pm25_purifier_ugm3=th.pm25_purifier_ugm3,
            hot_c=th.hot_c,
            min_lux=th.min_lux,
        ),
        last_action=ActionOut(
            kind=a.kind, at=a.at, confidence=a.confidence, confirmed=a.confirmed, counted=a.counted
        )
        if (a := hub.last_action)
        else None,
        sensor_source=hub.env.source,
        demo_auto=hub.demo_auto,
        demo_event=DemoEventOut(name=e[0], at=e[1]) if (e := hub.demo_event) else None,
        auto_devices=hub.auto_devices,
        auto_action=AutoActionOut(device_id=a.device_id, actuator=a.actuator, kind=a.kind, at=a.at)
        if (a := hub.auto_action)
        else None,
    )
