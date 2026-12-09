"""Commands to devices over MQTT (`desksense/v1/<device_id>/cmd`).

A device that can switch things (relay, smart plug, the virtual room) lists them in its
retained status as `"actuators": {"purifier": false, ...}`. The dashboard may only send
`set` for actuators the device itself declared, so a plain sensor node never receives a
command. `sim_scenario` is accepted by virtual sensors (desksense.sim) only.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from desksense.domain.models import ReminderKind, UserResponse
from desksense.engine.arbiter import ReminderRecord
from desksense.service import Hub

log = logging.getLogger(__name__)

# (device_id, payload) -> sent?
CommandSink = Callable[[str, dict[str, Any]], bool]

DeviceOp = Literal["set", "sim_scenario"]

# The appliance that resolves each reminder.
REMINDER_ACTUATOR: dict[ReminderKind, str] = {
    ReminderKind.VENTILATE: "window",
    ReminderKind.PURIFIER_ON: "purifier",
    ReminderKind.LIGHT_ON: "lamp",
    ReminderKind.COOL_ON: "ac",
}


class DeviceCommandIn(BaseModel):
    op: DeviceOp
    args: dict[str, Any] = Field(default_factory=dict)


class DeviceCommandOut(BaseModel):
    id: str
    device_id: str
    op: DeviceOp


class Suggestion(BaseModel):
    """A connected appliance that would resolve the active reminder."""

    device_id: str
    actuator: str


class DeviceCommands:
    """Late-bound MQTT publisher: the MQTT client only exists while the app runs."""

    def __init__(self) -> None:
        self.sink: CommandSink | None = None

    def send(self, device_id: str, op: str, args: dict[str, Any]) -> str | None:
        if self.sink is None:
            return None
        cmd_id = uuid.uuid4().hex[:12]
        payload = {"schema": 1, "id": cmd_id, "op": op, "args": args}
        return cmd_id if self.sink(device_id, payload) else None


def suggest(hub: Hub, kind: ReminderKind) -> Suggestion | None:
    """An online device of the current source (real / virtual) whose matching actuator is off."""
    actuator = REMINDER_ACTUATOR.get(kind)
    if actuator is None:
        return None
    candidates = [
        d
        for d in hub.env.devices.values()
        if d.state == "online"
        and d.actuators.get(actuator) is False
        and d.simulated == (hub.env.source == "sim")
    ]
    if not candidates:
        return None
    best = min(candidates, key=lambda d: d.device_id)
    return Suggestion(device_id=best.device_id, actuator=actuator)


def auto_switch(
    hub: Hub, commands: DeviceCommands
) -> Callable[[ReminderRecord], tuple[str, str] | None]:
    """Auto devices mode: switch the suggested appliance on and mark the reminder done."""

    def handle(record: ReminderRecord) -> tuple[str, str] | None:
        suggestion = suggest(hub, record.reminder.kind)
        if suggestion is None or not switch_on(commands, suggestion):
            return None
        hub.respond(record.reminder.id, UserResponse.DONE)
        return suggestion.device_id, suggestion.actuator

    return handle


def switch_on(commands: DeviceCommands, suggestion: Suggestion) -> bool:
    return commands.send(suggestion.device_id, "set", {suggestion.actuator: True}) is not None


def actuate_simulated(hub: Hub, commands: DeviceCommands, kind: ReminderKind) -> None:
    """After "Đã làm" in a demo: the person did it by hand, so the virtual room follows."""
    actuator = REMINDER_ACTUATOR.get(kind)
    if actuator is None or hub.env.source != "sim":
        return
    for device in hub.env.devices.values():
        if device.simulated and device.state == "online" and actuator in device.actuators:
            commands.send(device.device_id, "set", {actuator: True})


def devices_router(hub: Hub, commands: DeviceCommands) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/devices/{device_id}/cmd",
        status_code=202,
        responses={
            404: {"description": "Unknown device"},
            409: {"description": "Device offline"},
            422: {"description": "Not an actuator of this device / not a virtual sensor"},
            503: {"description": "MQTT unavailable"},
        },
    )
    def post_device_cmd(device_id: str, body: DeviceCommandIn) -> DeviceCommandOut:
        """`set`: switch actuators the device declared, e.g. {"purifier": true}.
        `sim_scenario` (virtual sensors only): {"name": "stuffy" | "smoky" | "dark" | "reset"}."""
        device = hub.env.devices.get(device_id)
        if device is None:
            raise HTTPException(404, "Unknown device")
        if device.state != "online":
            raise HTTPException(409, "Device is offline")
        if body.op == "set":
            bad = [
                k
                for k, v in body.args.items()
                if k not in device.actuators or not isinstance(v, bool)
            ]
            if bad or not body.args:
                raise HTTPException(422, f"Not a switchable actuator of {device_id}: {bad}")
        elif not device.simulated:
            raise HTTPException(422, "Scenarios only exist on virtual sensors")
        cmd_id = commands.send(device_id, body.op, body.args)
        if cmd_id is None:
            raise HTTPException(503, "MQTT is not available")
        return DeviceCommandOut(id=cmd_id, device_id=device_id, op=body.op)

    return router
