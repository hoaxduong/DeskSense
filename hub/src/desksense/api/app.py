"""FastAPI app: JSON API + SSE under /api, and the static dashboard at / (ADR 0004)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from fastapi.sse import EventSourceResponse, ServerSentEvent
from fastapi.staticfiles import StaticFiles

from desksense import __version__
from desksense.api.schemas import (
    PresenceIn,
    ReminderOut,
    ResponseIn,
    StateOut,
    TelemetryPoint,
    reminder_out,
    state_out,
    telemetry_point,
)
from desksense.api.vision import vision_router
from desksense.config import Settings
from desksense.db.store import Store
from desksense.domain.models import Presence
from desksense.engine.arbiter import ReminderNotActiveError
from desksense.sensors.mqtt_ingest import MqttIngest
from desksense.service import Hub, Retention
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
        ticker = asyncio.create_task(hub.run(settings.tick_seconds))
        try:
            yield
        finally:
            if owned and detector is not None:
                await asyncio.to_thread(detector.stop)
            ticker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await ticker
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
    app.include_router(_api_router(hub, vision))

    if settings.web_dir is not None:
        if settings.web_dir.is_dir():
            app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
        else:
            log.warning("web_dir %s not found; serving API only", settings.web_dir)

    return app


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


def _api_router(hub: Hub, vision: Vision) -> APIRouter:
    api = APIRouter(prefix="/api")
    api.include_router(vision_router(vision))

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
        try:
            record = hub.respond(reminder_id, body.action)
        except ReminderNotActiveError as exc:
            raise HTTPException(
                409, "Reminder is not active (already answered or cleared)"
            ) from exc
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
                else:
                    yield ServerSentEvent(event="state", data=state_out(hub))
        finally:
            hub.unsubscribe(queue)

    return api
