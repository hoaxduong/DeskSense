"""The hub: single source of truth (ADR 0006).

Owns presence, environment, the arbiter and fan-out of change events to SSE subscribers.
All mutation happens on the asyncio event loop (MQTT messages are marshalled onto it).
Persistence (optional `Store`) is write-through: memory is authoritative while running,
the database makes it survive restarts (`restore()`).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from desksense.domain.models import Context, Presence, ReminderKind, UserResponse
from desksense.engine.arbiter import DEMO_POLICY, Arbiter, ReminderRecord
from desksense.engine.rules import Thresholds, evaluate
from desksense.fall.alert import FallAction, FallAlert, FallMonitor
from desksense.fall.sensing import CsiBatch, WifiSensing
from desksense.sensors.aggregator import EnvAggregator, SensorSource, TelemetrySample
from desksense.vision.actions import ActionEvent, ActionKind

if TYPE_CHECKING:
    from desksense.db.store import Store

log = logging.getLogger(__name__)

AT_DESK = (Presence.SITTING, Presence.STANDING)

Clock = Callable[[], datetime]

HEARTBEAT = timedelta(minutes=1)
PRUNE_EVERY = timedelta(hours=1)


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _dt(value: Any) -> datetime | None:
    return datetime.fromisoformat(value) if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class Retention:
    telemetry: timedelta = timedelta(days=30)
    reminders: timedelta = timedelta(days=365)
    # Restart shorter than this (deploy, crash) restores presence instead of UNKNOWN.
    presence_restore: timedelta = timedelta(minutes=5)


DemoScenario = Literal["sit_long", "thirsty", "reset", "drink", "stretch"]


@dataclass(frozen=True, slots=True)
class AutoAction:
    """An appliance the hub switched on by itself (auto devices mode)."""

    device_id: str
    actuator: str
    kind: ReminderKind
    at: datetime


class DemoModeOffError(Exception):
    """Demo scenarios only run while the hub uses the virtual room (sensor source "sim")."""


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class HandledAction:
    """An action seen by the camera and what the hub did with it (shown on the dashboard)."""

    kind: ActionKind
    at: datetime
    confidence: float
    confirmed: ReminderKind | None  # reminder auto-confirmed as "Đã làm", if any
    counted: bool  # changed hub state (hydration time / sitting break)


@dataclass(frozen=True, slots=True)
class HubEvent:
    kind: Literal["state", "telemetry", "csi"]
    sample: TelemetrySample | None = None
    csi: CsiBatch | None = None


class Hub:
    def __init__(  # noqa: PLR0913
        self,
        thresholds: Thresholds | None = None,
        arbiter: Arbiter | None = None,
        clock: Clock = utcnow,
        store: Store | None = None,
        retention: Retention | None = None,
        *,
        min_drink_confidence: float = 0.8,
        sensor_source: SensorSource = "real",
        fall: FallMonitor | None = None,
    ) -> None:
        self.clock = clock
        self.store = store
        self.retention = retention or Retention()
        self.thresholds = thresholds or Thresholds()
        self.arbiter = arbiter or Arbiter()
        self.env = EnvAggregator(max_age=self.thresholds.env_max_age, source=sensor_source)
        self._normal_policy = self.arbiter.policy
        if sensor_source == "sim":
            self.arbiter.use_policy(DEMO_POLICY)

        now = clock()
        self.presence = Presence.UNKNOWN
        self.presence_since = now
        self.presence_source = "manual"  # until on-device vision is implemented
        self.at_desk_since: datetime | None = None
        self.seated_since: datetime | None = None
        self.last_hydrate_at: datetime | None = None
        # Pose-only "drinks" (no cup seen) are too ambiguous to count; tune via settings.
        self.min_drink_confidence = min_drink_confidence
        self.last_action: HandledAction | None = None
        # Demo autopilot (sim mode): random events; the last one is shown in the 3D room.
        self.demo_auto = True
        # Auto devices: switch the matching appliance on by itself instead of asking.
        self.auto_devices = False
        # Set by the API (it owns the MQTT commands): handles a new reminder by itself and
        # returns the (device_id, actuator) it switched on, or None to show the reminder.
        self.auto_handler: Callable[[ReminderRecord], tuple[str, str] | None] | None = None
        self.auto_action: AutoAction | None = None
        self.demo_event: tuple[str, datetime] | None = None
        # WiFi sensing (CSI) -> fall detection -> alert to relatives (ADR 0011).
        self.wifi = WifiSensing()
        self.fall = fall or FallMonitor(["Gia đình", "Hàng xóm"])
        self._wifi_level = self.wifi.level(now)
        # Set by the API: the alert is over, the virtual person may get up again.
        self.fall_resolved_handler: Callable[[FallAlert], None] | None = None

        self._subscribers: set[asyncio.Queue[HubEvent]] = set()
        self._last_heartbeat: datetime | None = None
        self._last_prune: datetime | None = None

    # ---- derived values -------------------------------------------------
    def seated_minutes(self, now: datetime) -> float:
        if self.presence is not Presence.SITTING or self.seated_since is None:
            return 0.0
        return (now - self.seated_since).total_seconds() / 60

    def minutes_since_hydrate(self, now: datetime) -> float | None:
        ref = self.last_hydrate_at or self.at_desk_since
        return None if ref is None else (now - ref).total_seconds() / 60

    def context(self, now: datetime) -> Context:
        return Context(
            now=now,
            presence=self.presence,
            presence_since=self.at_desk_since or self.presence_since,
            env=self.env.reading(),
            seated_minutes=self.seated_minutes(now),
            last_hydrate_at=self.last_hydrate_at,
        )

    # ---- inputs ----------------------------------------------------------
    def set_presence(self, presence: Presence, source: str = "manual") -> None:
        now = self.clock()
        self.presence_source = source
        if presence is self.presence:
            return
        was_at_desk = self.presence in AT_DESK
        self.presence, self.presence_since = presence, now

        if presence in AT_DESK and not was_at_desk:
            self.at_desk_since = now
        elif presence not in AT_DESK:
            self.at_desk_since = None

        if presence is Presence.SITTING:
            self.seated_since = self.seated_since or now
        else:
            self.seated_since = None  # standing up / leaving counts as a break
        if self.store:
            store = self.store
            self._db(lambda: store.log_presence(presence, source, now))
        self._save_hub_state(now)
        self.tick()
        self._publish(HubEvent("state"))

    def on_mqtt(self, device_id: str, kind: str, payload: dict[str, Any]) -> None:
        now = self.clock()
        if kind == "telemetry":
            sample = self.env.ingest_telemetry(device_id, payload, now)
            if self.store:
                store, device = self.store, self.env.devices[device_id]
                self._db(lambda: store.add_telemetry(sample, device))
            self._publish(HubEvent("telemetry", sample))
            self.tick()
            self._publish(HubEvent("state"))
        elif kind == "csi":
            self._on_csi(device_id, payload, now)
        elif kind == "status":
            was_simulated = device_id in self.env.devices and self.env.devices[device_id].simulated
            device = self.env.ingest_status(device_id, payload, now)
            if self.store:
                store = self.store
                self._db(lambda: store.upsert_device(device))
                if device.simulated and not was_simulated:
                    self._save_hub_state(now)  # remember it is virtual across restarts
            if device.simulated != was_simulated:
                self.tick()  # its samples now count for the other source
            self._publish(HubEvent("state"))

    def set_sensor_source(self, source: SensorSource) -> None:
        """Real sensors or the virtual room; reminders and charts follow immediately."""
        if source == self.env.source:
            return
        now = self.clock()
        self.env.source = source
        self.arbiter.use_policy(DEMO_POLICY if source == "sim" else self._normal_policy)
        log.info("Sensor source: %s", source)
        self._save_hub_state(now)
        self.tick()
        self._publish(HubEvent("state"))

    def set_demo_auto(self, on: bool) -> None:
        self.demo_auto = on
        self._save_hub_state(self.clock())
        self._publish(HubEvent("state"))

    def note_demo_event(self, name: str) -> None:
        self.demo_event = (name, self.clock())
        self._publish(HubEvent("state"))

    def demo(self, scenario: DemoScenario) -> None:
        """Demo mode only: jump the timers behind the move/hydrate reminders, or act as if
        the camera saw a drink or a stretch (confirms the reminder, animates the 3D room)."""
        if self.env.source != "sim":
            raise DemoModeOffError
        now = self.clock()
        th = self.thresholds
        if scenario == "sit_long":
            if self.presence is not Presence.SITTING:
                self.set_presence(Presence.SITTING)
            self.seated_since = now - timedelta(minutes=th.max_seated_minutes + 1)
            self.at_desk_since = min(self.at_desk_since or now, self.seated_since)
        elif scenario == "thirsty":
            self.last_hydrate_at = now - timedelta(minutes=th.hydrate_every_minutes + 1)
        elif scenario == "reset":
            self.last_hydrate_at = now
            if self.presence is Presence.SITTING:
                self.seated_since = now
        else:
            kind = ActionKind.DRINK if scenario == "drink" else ActionKind.STRETCH
            self.on_action(ActionEvent(kind=kind, at=now, confidence=1.0, reason="demo"))
            return
        log.info("Demo: %s", scenario)
        self._save_hub_state(now)
        self.tick()
        self._publish(HubEvent("state"))

    def respond(self, reminder_id: str, action: UserResponse) -> ReminderRecord:
        now = self.clock()
        record = self.arbiter.respond(reminder_id, action, now)
        if action is UserResponse.DONE:
            if record.reminder.kind is ReminderKind.HYDRATE:
                self.last_hydrate_at = now
            elif record.reminder.kind is ReminderKind.MOVE and self.presence is Presence.SITTING:
                self.seated_since = now
        self._save_reminders()
        if self.store:
            store, snapshot = self.store, self.arbiter.snapshot()
            self._db(lambda: store.set_state("arbiter", snapshot, now))
        self._save_hub_state(now)
        self.tick()
        self._publish(HubEvent("state"))
        return record

    def on_action(self, event: ActionEvent) -> None:
        """Camera-detected action. Confirms the matching active reminder ("Đã làm") or, with
        no reminder showing, updates the state the reminder is based on."""
        now = self.clock()
        active = self.arbiter.active
        active_kind = active.reminder.kind if active else None
        confirmed: ReminderKind | None = None
        counted = False

        if event.kind is ActionKind.DRINK:
            if event.confidence >= self.min_drink_confidence:
                counted = True
                if active and active_kind is ReminderKind.HYDRATE:
                    self.respond(active.reminder.id, UserResponse.DONE)
                    confirmed = ReminderKind.HYDRATE
                else:
                    self.last_hydrate_at = now
        elif active and active_kind is ReminderKind.MOVE:
            self.respond(active.reminder.id, UserResponse.DONE)  # resets the sitting timer
            confirmed, counted = ReminderKind.MOVE, True
        elif event.kind is ActionKind.EXERCISE and self.presence is Presence.SITTING:
            # 15 s of real movement counts as a break even without a reminder; a single
            # stretch does not (it only confirms a MOVE reminder that is showing).
            self.seated_since, counted = now, True

        self.last_action = HandledAction(event.kind, now, event.confidence, confirmed, counted)
        log.info("Action %s -> confirmed=%s counted=%s", event.kind, confirmed, counted)
        if counted and confirmed is None:
            self._save_hub_state(now)
            self.tick()
        self._publish(HubEvent("state"))

    # ---- WiFi sensing and falls ------------------------------------------------------
    def _on_csi(self, device_id: str, payload: dict[str, Any], now: datetime) -> None:
        device = self.env.devices.get(device_id)
        # Same rule as readings: only the nodes of the current source (real / virtual room).
        if device is None or device.simulated != (self.env.source == "sim"):
            return
        batch, events = self.wifi.ingest(device_id, payload, now)
        if batch is None:
            return
        self._publish(HubEvent("csi", csi=batch))
        changed = bool(events)
        for event in events:
            log.info("WiFi sensing %s: %s (peak %.1f)", device_id, event.kind, event.peak)
            if event.kind == "fall":
                alert = self.fall.detect(device_id, event.at, event.confidence, event.peak, now)
                if alert is not None:
                    log.warning("Fall on %s (confidence %.2f)", device_id, alert.confidence)
                    self._save_fall(now)
                    self.tick()  # clears the reminder on screen
        level = self.wifi.level(now)
        if level != self._wifi_level:
            self._wifi_level, changed = level, True
        if changed:
            self._publish(HubEvent("state"))

    def fall_tick(self) -> None:
        """Alert timers (countdown, repeat notifications); called every second."""
        now = self.clock()
        changed = self.fall.tick(now)
        level = self.wifi.level(now)
        if level != self._wifi_level:  # sensing node went quiet
            self._wifi_level, changed = level, True
        if changed:
            self._save_fall(now)
            self._publish(HubEvent("state"))

    def respond_fall(self, alert_id: str, action: FallAction, by: str | None = None) -> FallAlert:
        now = self.clock()
        alert = self.fall.respond(alert_id, action, now, by)
        log.info("Fall alert %s: %s by %s -> %s", alert_id, action, by, alert.status)
        self._save_fall(now)
        if not alert.active:
            if self.fall_resolved_handler is not None:
                self.fall_resolved_handler(alert)
            self.tick()  # reminders resume
        self._publish(HubEvent("state"))
        return alert

    async def run_fall(self, interval_s: float = 1.0) -> None:
        while True:
            await asyncio.sleep(interval_s)
            self.fall_tick()

    def _save_fall(self, now: datetime) -> None:
        if self.store:
            store, snapshot = self.store, self.fall.snapshot()
            self._db(lambda: store.set_state("fall", snapshot, now))

    def tick(self) -> bool:
        """Re-evaluate rules; returns True if the active reminder changed."""
        now = self.clock()
        # While someone may be lying on the floor, no "drink water" or "open the window".
        candidates = [] if self.fall.active else evaluate(self.context(now), self.thresholds)
        changed = self.arbiter.update(now, candidates)
        self._save_reminders()
        if changed:
            active = self.arbiter.active
            log.info("Active reminder: %s", active.reminder.kind if active else None)
            if active is not None:
                self._auto_handle(active, now)
        return changed

    def _auto_handle(self, record: ReminderRecord, now: datetime) -> None:
        if not self.auto_devices or self.auto_handler is None:
            return
        kind = record.reminder.kind
        switched = self.auto_handler(record)
        if switched is not None:
            log.info("Auto devices: %s -> %s/%s", kind, *switched)
            self.auto_action = AutoAction(*switched, kind=kind, at=now)

    def set_auto_devices(self, on: bool) -> None:
        self.auto_devices = on
        now = self.clock()
        self._save_hub_state(now)
        if on and self.arbiter.active is not None:
            self._auto_handle(self.arbiter.active, now)
        self._publish(HubEvent("state"))

    async def run(self, interval_s: float) -> None:
        """Periodic re-evaluation (time-based rules: sitting, hydration, staleness)."""
        while True:
            await asyncio.sleep(interval_s)
            self.tick()
            self._publish(HubEvent("state"))
            self.housekeeping()

    # ---- persistence -------------------------------------------------------
    def restore(self) -> None:
        """Reload state saved by a previous run. Call once, before serving."""
        if self.store is None:
            return
        store, now = self.store, self.clock()
        cleared = store.clear_active_reminders(now)
        self.arbiter.restore(
            store.recent_reminders(self.arbiter.policy.history_size), store.get_state("arbiter")
        )
        self.env.restore(store.telemetry_since(now - self.env.retention), store.devices())

        # An unanswered fall must survive a restart: the countdown and repeats carry on.
        self.fall.restore(store.get_state("fall"))
        saved = store.get_state("hub") or {}
        for device_id in saved.get("simulated_devices", []):
            if device_id in self.env.devices:
                self.env.devices[device_id].simulated = True
        if saved.get("sensor_source") in ("real", "sim"):
            self.env.source = saved["sensor_source"]
        if self.env.source == "sim":
            self.arbiter.use_policy(DEMO_POLICY)
        self.demo_auto = bool(saved.get("demo_auto", True))
        self.auto_devices = bool(saved.get("auto_devices", False))
        self.last_hydrate_at = _dt(saved.get("last_hydrate_at"))
        alive_at = _dt(saved.get("alive_at"))
        restored = alive_at is not None and now - alive_at <= self.retention.presence_restore
        if restored:
            self.presence = Presence(saved.get("presence", Presence.UNKNOWN))
            self.presence_source = str(saved.get("presence_source", "manual"))
            self.presence_since = _dt(saved.get("presence_since")) or now
            self.at_desk_since = _dt(saved.get("at_desk_since"))
            self.seated_since = _dt(saved.get("seated_since"))
        log.info(
            "Restored %d samples, %d reminders (%d cleared), presence %s",
            len(self.env.samples),
            len(self.arbiter.history),
            cleared,
            self.presence if restored else "not restored (hub was down too long)",
        )
        self._save_hub_state(now)

    def housekeeping(self) -> None:
        """Heartbeat (for presence restore) and retention pruning; called from run()."""
        now = self.clock()
        if self._last_heartbeat is None or now - self._last_heartbeat >= HEARTBEAT:
            self._save_hub_state(now)
        if self.store and (self._last_prune is None or now - self._last_prune >= PRUNE_EVERY):
            self._last_prune = now
            store = self.store

            def prune() -> None:
                result = store.prune(
                    telemetry_before=now - self.retention.telemetry,
                    reminders_before=now - self.retention.reminders,
                )
                log.info("Pruned old rows: %s", result)

            self._db(prune)

    def _save_reminders(self) -> None:
        changes = self.arbiter.drain_changes()
        if self.store and changes:
            store = self.store
            self._db(lambda: store.save_reminders(changes))

    def _save_hub_state(self, now: datetime) -> None:
        if self.store is None:
            return
        self._last_heartbeat = now
        store = self.store
        value = {
            "presence": self.presence.value,
            "presence_source": self.presence_source,
            "presence_since": _iso(self.presence_since),
            "at_desk_since": _iso(self.at_desk_since),
            "seated_since": _iso(self.seated_since),
            "last_hydrate_at": _iso(self.last_hydrate_at),
            "alive_at": _iso(now),
            "sensor_source": self.env.source,
            "demo_auto": self.demo_auto,
            "auto_devices": self.auto_devices,
            "simulated_devices": sorted(
                d.device_id for d in self.env.devices.values() if d.simulated
            ),
        }
        self._db(lambda: store.set_state("hub", value, now))

    @staticmethod
    def _db(action: Callable[[], object]) -> None:
        """A failing write (disk full, SD card error) must not take the hub down."""
        try:
            action()
        except Exception:
            log.exception("Database write failed; continuing in memory")

    # ---- fan-out ---------------------------------------------------------
    def subscribe(self) -> asyncio.Queue[HubEvent]:
        queue: asyncio.Queue[HubEvent] = asyncio.Queue(maxsize=100)
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[HubEvent]) -> None:
        self._subscribers.discard(queue)

    def _publish(self, event: HubEvent) -> None:
        for queue in list(self._subscribers):
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                # Slow client: drop its backlog and send a fresh snapshot instead
                # (a "state" event fully supersedes everything before it).
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(HubEvent("state"))
