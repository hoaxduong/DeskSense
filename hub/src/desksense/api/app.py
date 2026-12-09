"""FastAPI app: JSON API + SSE under /api, and the static dashboard at / (ADR 0004)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles

from desksense import __version__
from desksense.api.autopilot import Autopilot
from desksense.api.devices import (
    DeviceCommands,
    actuate_simulated,
    auto_switch,
    devices_router,
    suggest,
    switch_on,
)
from desksense.api.schemas import (
    AutoDevicesIn,
    CsiPoint,
    DemoAutoIn,
    DemoIn,
    FallAlertOut,
    FallRespondIn,
    PresenceIn,
    ReminderOut,
    ResponseIn,
    SensorSourceIn,
    StateOut,
    TelemetryPoint,
    csi_points,
    fall_alert_out,
    reminder_out,
    state_out,
    telemetry_point,
)
from desksense.api.vision import vision_router
from desksense.config import Settings
from desksense.db.store import Store
from desksense.domain.models import Presence, UserResponse
from desksense.engine.arbiter import ReminderNotActiveError
from desksense.fall.alert import (
    FallActionNotAllowedError,
    FallAlert,
    FallAlertNotActiveError,
    FallMonitor,
    FallPolicy,
)
from desksense.sensors.mqtt_ingest import MqttIngest
from desksense.service import DemoModeOffError, Hub, Retention
from desksense.vision.actions import ActionEvent
from desksense.vision.detector import PresenceDetector
from desksense.vision.runtime import Vision, build_detector

log = logging.getLogger(__name__)

SSE_HEARTBEAT_S = 15.0


def build_hub(settings: Settings) -> Hub:
    """Production wiring: database (migrated on open) + retention from settings."""
    store = Store.open(settings.db_path) if settings.db_path is not None else None
    return Hub(
        store=store,
        retention=Retention(
            telemetry=timedelta(days=settings.telemetry_retention_days),
            reminders=timedelta(days=settings.reminder_retention_days),
            presence_restore=timedelta(seconds=settings.presence_restore_seconds),
        ),
        min_drink_confidence=settings.vision_min_drink_confidence,
        sensor_source=settings.sensor_source,
        fall=FallMonitor(
            settings.fall_contacts,
            FallPolicy(
                check_for=timedelta(seconds=settings.fall_check_seconds),
                renotify_every=timedelta(seconds=settings.fall_renotify_seconds),
                max_rounds=settings.fall_max_rounds,
            ),
        ),
    )


def create_app(
    settings: Settings | None = None,
    hub: Hub | None = None,
    detector: PresenceDetector | None = None,
) -> FastAPI:
    """`detector` is for tests (driven by hand, not started); otherwise it is built from
    settings when vision is enabled, and its thread runs for the app's lifetime."""
    settings = settings or Settings()
    hub = hub or build_hub(settings)
    loop_ref: list[asyncio.AbstractEventLoop] = []
    vision, owned = _setup_vision(settings, hub, detector, loop_ref)
    detector = vision.detector
    commands = DeviceCommands()
    autopilot = Autopilot(hub, commands)
    hub.auto_handler = auto_switch(hub, commands)
    hub.fall_resolved_handler = _get_up(hub, commands)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        loop_ref.append(asyncio.get_running_loop())
        hub.restore()
        vision.restore()
        if owned and detector is not None:
            detector.start()
        ingest: MqttIngest | None = None
        if settings.mqtt_enabled:
            ingest = MqttIngest(settings, asyncio.get_running_loop(), hub.on_mqtt)
            ingest.start()
            commands.sink = ingest.publish_cmd
        ticker = asyncio.create_task(hub.run(settings.tick_seconds))
        autopilot_task = asyncio.create_task(autopilot.run())
        fall_task = asyncio.create_task(hub.run_fall())
        try:
            yield
        finally:
            if owned and detector is not None:
                await asyncio.to_thread(detector.stop)
            ticker.cancel()
            autopilot_task.cancel()
            fall_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ticker
            commands.sink = None
            if ingest:
                ingest.stop()
            if hub.store:
                hub.store.close()

    app = FastAPI(
        title="DeskSense hub API",
        version=__version__,
        lifespan=lifespan,
        openapi_url="/api/openapi.json",
        docs_url="/api/docs",
        redoc_url=None,
    )
    app.state.hub = hub
    app.state.vision = vision
    app.state.commands = commands
    app.include_router(_api_router(hub, vision, commands))

    if settings.web_dir is not None:
        if settings.web_dir.is_dir():
            app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
        else:
            log.warning("web_dir %s not found; serving API only", settings.web_dir)

    return app


def _get_up(hub: Hub, commands: DeviceCommands) -> Callable[[FallAlert], None]:
    """The virtual person lies on the floor until the fall alert is over."""

    def handler(alert: FallAlert) -> None:
        device = hub.env.devices.get(alert.device_id)
        if device is not None and device.simulated:
            commands.send(alert.device_id, "sim_scenario", {"name": "get_up"})

    return handler


def _setup_vision(
    settings: Settings,
    hub: Hub,
    detector: PresenceDetector | None,
    loop_ref: list[asyncio.AbstractEventLoop],
) -> tuple[Vision, bool]:
    """Returns the vision facade and whether the app owns (starts/stops) the detector."""

    def report_presence(presence: Presence) -> None:
        # Called from the vision thread (or the loop itself): marshal onto the event loop.
        if loop_ref:
            loop_ref[0].call_soon_threadsafe(hub.set_presence, presence, "vision")

    def report_action(event: ActionEvent) -> None:
        if loop_ref:
            loop_ref[0].call_soon_threadsafe(hub.on_action, event)

    owned, setup_error = False, None
    if detector is None and settings.vision_enabled:
        try:
            detector, owned = build_detector(settings, report_presence, report_action), True
        except Exception as exc:
            log.exception("Vision disabled: setup failed")
            setup_error = str(exc)
    debug_for = timedelta(minutes=settings.vision_debug_minutes)
    return Vision(hub, detector, debug_for, setup_error), owned


def _api_router(hub: Hub, vision: Vision, commands: DeviceCommands) -> APIRouter:
    api = APIRouter(prefix="/api")
    api.include_router(vision_router(vision))
    api.include_router(devices_router(hub, commands))
    api.include_router(_demo_router(hub))
    api.include_router(_fall_router(hub))

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @api.get("/state")
    def get_state() -> StateOut:
        return state_out(hub)

    @api.get("/telemetry")
    def get_telemetry(minutes: int = Query(default=180, ge=1, le=24 * 60)) -> list[TelemetryPoint]:
        since = hub.clock() - timedelta(minutes=minutes)
        return [telemetry_point(s) for s in hub.env.history(since)]

    @api.get("/reminders")
    def get_reminders(limit: int = Query(default=50, ge=1, le=200)) -> list[ReminderOut]:
        return [reminder_out(r) for r in hub.arbiter.history[:limit]]

    @api.post("/reminders/{reminder_id}/response", responses={409: {"description": "Not active"}})
    def post_response(reminder_id: str, body: ResponseIn) -> ReminderOut:
        active = hub.arbiter.active
        suggestion = (
            suggest(hub, active.reminder.kind)
            if body.use_suggestion and active and active.reminder.id == reminder_id
            else None
        )
        try:
            record = hub.respond(reminder_id, body.action)
        except ReminderNotActiveError as exc:
            raise HTTPException(
                409, "Reminder is not active (already answered or cleared)"
            ) from exc
        if body.action is UserResponse.DONE:
            if suggestion is not None:
                switch_on(commands, suggestion)
            else:
                actuate_simulated(hub, commands, record.reminder.kind)
        return reminder_out(record)

    @api.put("/presence")
    def put_presence(body: PresenceIn) -> StateOut:
        """Manual presence (when vision is off, or to override it until the next change)."""
        hub.set_presence(body.state, source="manual")
        return state_out(hub)

    @api.get("/events", response_class=EventSourceResponse)
    async def events(request: Request) -> AsyncIterator[ServerSentEvent]:
        """Realtime stream. Every `state` event is a full snapshot, so a reconnecting
        client is up to date after the first event (no replay needed)."""
        queue = hub.subscribe()
        try:
            yield ServerSentEvent(event="state", data=state_out(hub), retry=3000)
            while not await request.is_disconnected():
                try:
                    ev = await asyncio.wait_for(queue.get(), SSE_HEARTBEAT_S)
                except TimeoutError:
                    yield ServerSentEvent(comment="ping")
                    continue
                if ev.kind == "telemetry" and ev.sample is not None:
                    yield ServerSentEvent(event="telemetry", data=telemetry_point(ev.sample))
                elif ev.kind == "csi" and ev.csi is not None:
                    yield ServerSentEvent(event="csi", data=csi_points(ev.csi.samples))
                else:
                    yield ServerSentEvent(event="state", data=state_out(hub))
        finally:
            hub.unsubscribe(queue)

    return api


def _demo_router(hub: Hub) -> APIRouter:
    """Sensor source switch and demo controls (scenarios, random events)."""
    demo = APIRouter()

    @demo.put("/sensor-source")
    def put_sensor_source(body: SensorSourceIn) -> StateOut:
        """`real`: physical sensors; `sim`: the virtual room (demo, reminders repeat fast)."""
        hub.set_sensor_source(body.source)
        return state_out(hub)

    @demo.put("/auto-devices")
    def put_auto_devices(body: AutoDevicesIn) -> StateOut:
        """Switch matching appliances on by themselves instead of asking (any sensor source)."""
        hub.set_auto_devices(body.on)
        return state_out(hub)

    @demo.put("/demo/auto")
    def put_demo_auto(body: DemoAutoIn) -> StateOut:
        """Random demo events on/off (they only run in sim mode)."""
        hub.set_demo_auto(body.on)
        return state_out(hub)

    @demo.post("/demo", responses={409: {"description": "Not in demo (sim) mode"}})
    def post_demo(body: DemoIn) -> StateOut:
        """Demo mode: `sit_long` / `thirsty` push the timers past the move / hydrate
        thresholds, `reset` restarts them, `drink` / `stretch` act as a camera detection."""
        try:
            hub.demo(body.scenario)
        except DemoModeOffError as exc:
            raise HTTPException(
                409, "Switch to the virtual room (sensor source sim) first"
            ) from exc
        return state_out(hub)

    return demo


def _fall_router(hub: Hub) -> APIRouter:
    """WiFi sensing (CSI) and the fall alert flow (ADR 0011)."""
    fall = APIRouter()

    @fall.get("/csi")
    def get_csi(seconds: int = Query(default=60, ge=1, le=120)) -> list[CsiPoint]:
        """Recent WiFi sensing motion samples (for the chart)."""
        return csi_points(hub.wifi.series(hub.clock() - timedelta(seconds=seconds)))

    @fall.get("/falls")
    def get_falls() -> list[FallAlertOut]:
        """Recent fall alerts, newest first."""
        return [fall_alert_out(a) for a in hub.fall.history]

    @fall.post(
        "/falls/{alert_id}/respond",
        responses={
            404: {"description": "No such open alert"},
            409: {"description": "Not allowed in the alert's status"},
        },
    )
    def post_fall_respond(alert_id: str, body: FallRespondIn) -> FallAlertOut:
        """`ok`: the person is fine. `acknowledge` / `resolve`: a relative is on the way /
        has helped (simulated relative's phone on the dashboard)."""
        try:
            alert = hub.respond_fall(alert_id, body.action, body.by)
        except FallAlertNotActiveError as exc:
            raise HTTPException(404, "Fall alert is not open (already resolved?)") from exc
        except FallActionNotAllowedError as exc:
            raise HTTPException(409, str(exc)) from exc
        return fall_alert_out(alert)

    return fall
