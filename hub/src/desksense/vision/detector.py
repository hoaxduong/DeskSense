"""PresenceDetector: capture -> pose -> classify -> filter, at a low frame rate.

Runs on its own thread (capture and inference block); reports presence *changes* through
`on_change`, which the caller marshals onto the asyncio loop (like MqttIngest does), e.g.:

    loop.call_soon_threadsafe(hub.set_presence, presence, "vision")

The thread owns the camera: it opens it (retrying while unplugged), closes it when paused.
Frames are dropped as soon as they are classified (ADR 0002). What is kept for the debug view
(`last`) is numbers only: frame statistics, keypoints, the observation and timings.
"""

from __future__ import annotations

import dataclasses
import logging
import math
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from desksense.domain.models import Presence
from desksense.vision.actions import (
    ActionConfig,
    ActionEvent,
    ActionTracker,
    Anchor,
    FrameCues,
    anchor_from,
    cues,
)
from desksense.vision.classify import ClassifierConfig, Observation, classify
from desksense.vision.pose import (
    KP,
    Detection,
    Frame,
    FrameSource,
    FrameStats,
    ObjectDetector,
    Pose,
    PoseEstimator,
)
from desksense.vision.presence_filter import PresenceFilter

log = logging.getLogger(__name__)

Status = Literal["starting", "running", "paused", "error", "stopped"]
REOPEN_AFTER_MISSES = 10  # consecutive empty reads before the camera is reopened
RETRY_OPEN_S = 5.0
BURST_HOLD = timedelta(seconds=5)  # keep sampling fast this long after the last activity
AT_DESK = (Presence.SITTING, Presence.STANDING)


@dataclass(frozen=True, slots=True)
class VisionSnapshot:
    """Result of the latest cycle, for the debug view. Never contains pixels."""

    at: datetime
    stats: FrameStats | None
    poses: tuple[Pose, ...]
    observation: Observation | None
    capture_ms: float
    inference_ms: float
    detections: tuple[Detection, ...] = ()
    cues: FrameCues | None = None


class CalibrationError(ValueError):
    pass


class PresenceDetector:
    def __init__(  # noqa: PLR0913
        self,
        source: FrameSource,
        estimator: PoseEstimator,
        on_change: Callable[[Presence], None],
        *,
        fps: float = 1.0,
        classifier: ClassifierConfig | None = None,
        presence_filter: PresenceFilter | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        encoder: Callable[[Frame], bytes] | None = None,
        on_action: Callable[[ActionEvent], None] | None = None,
        objects: ObjectDetector | None = None,
        hands: ObjectDetector | None = None,
        actions: ActionConfig | None = None,
        burst_fps: float = 4.0,
    ) -> None:
        self.source = source
        self.estimator = estimator
        self.on_change = on_change
        self.fps = fps
        self.classifier = classifier or ClassifierConfig()
        self.filter = presence_filter or PresenceFilter()
        self.clock = clock
        # Live preview for the debug view: the latest frame as JPEG, in RAM only, overwritten
        # every cycle and dropped as soon as the preview window closes. Never written to disk.
        self.encoder = encoder
        self.preview_until: datetime | None = None
        self.preview: bytes | None = None
        # Actions (drink / stretch / exercise). While something may be happening the loop
        # samples at burst_fps so a 2-second sip is not missed at 1 fps.
        self.on_action = on_action
        self.objects = objects
        self.hands = hands
        self.tracker = ActionTracker(actions)
        self.burst_fps = burst_fps
        self.burst_until: datetime | None = None
        self.recent_actions: deque[ActionEvent] = deque(maxlen=20)
        self._prev_pose: tuple[Pose, datetime] | None = None
        self._anchor: Anchor | None = None

        self.status: Status = "stopped"
        self.error: str | None = None
        self.paused = False
        self.last: VisionSnapshot | None = None
        self.actual_fps: float | None = None

        self._opened = False
        self._misses = 0
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def last_observation(self) -> Observation | None:
        return self.last.observation if self.last else None

    # ---- one cycle (public so tests can drive it without a thread) ---------------
    def step(self) -> Presence:
        before = self.filter.state
        t0 = time.perf_counter()
        frame = self.source.read()
        t1 = time.perf_counter()
        now = self.clock()
        poses: list[Pose] = []
        detections: list[Detection] = []
        main: Pose | None = None
        frame_cues: FrameCues | None = None
        if frame is None:
            obs, stats = None, None
            self._misses += 1
        else:
            self._misses = 0
            stats = frame.stats
            poses = self.estimator.estimate(frame)
            obs = classify(poses, stats, self.classifier)
            frame_cues, detections, main = self._action_cues(frame, poses, obs, now)
            preview_on = self.preview_until is not None and now < self.preview_until
            self.preview = self.encoder(frame) if preview_on and self.encoder else None
            del frame  # pixels never outlive this call (except the RAM-only preview above)
        t2 = time.perf_counter()

        self.last = VisionSnapshot(
            now,
            stats,
            tuple(poses),
            obs,
            (t1 - t0) * 1000,
            (t2 - t1) * 1000,
            tuple(detections),
            frame_cues,
        )
        self._prev_pose = (main, now) if main is not None else None
        for event in self.tracker.update(frame_cues, now):
            log.info("Vision action %s (%.1f): %s", event.kind, event.confidence, event.reason)
            self.recent_actions.appendleft(event)
            if self.on_action:
                self.on_action(event)
        if self.tracker.busy:
            self.burst_until = now + BURST_HOLD

        if frame_cues is not None and frame_cues.in_action:
            state = self.filter.hold(now)  # drinking / arms up says nothing about sit vs stand
        else:
            state = self.filter.update(obs, now)
        if state is not before:
            log.info("Vision presence %s -> %s (%s)", before, state, obs.reason if obs else "-")
            self.on_change(state)
        return state

    def _action_cues(
        self, frame: Frame, poses: list[Pose], obs: Observation, now: datetime
    ) -> tuple[FrameCues | None, list[Detection], Pose | None]:
        """Cues for this frame, plus the detections and the clear pose (for motion), if any."""
        cfg = self.tracker.cfg
        clear = obs.presence in AT_DESK
        if not clear and self.filter.state not in AT_DESK:
            self._anchor = None  # nobody known to be at the desk
            return None, [], None
        main = max(poses, key=lambda p: p.score) if poses else None
        if clear and main is not None:
            self._anchor = anchor_from(main, now, cfg) or self._anchor
        anchor = self._anchor
        if anchor is not None and now - anchor.at > cfg.anchor_for:
            anchor = None
        # Motion only between clear frames: a degraded pose jumps around and looks like exercise.
        prev = self._prev_pose if clear else None
        # Hand detector on every frame with someone at the desk (~65 ms on a Pi 4): a palm over
        # the mouth is the most reliable drinking cue when the cup hides the face.
        detections: list[Detection] = list(self.hands.detect(frame)) if self.hands else []
        c = cues(main, detections, prev, now, cfg, anchor=anchor)
        # Cup detector: when something is at the mouth, or right after a clear frame the person
        # "vanished" (a cup in front of the face hides it from the pose model).
        occluded = not clear and anchor is not None
        if self.objects is not None and (occluded or (c is not None and c.drinking)):
            detections += self.objects.detect(frame)
            c = cues(main, detections, prev, now, cfg, anchor=anchor)
        if occluded:
            self.burst_until = now + BURST_HOLD
        return c, detections, main if clear else None

    def period(self) -> float:
        bursting = self.burst_until is not None and self.clock() < self.burst_until
        return 1.0 / (self.burst_fps if bursting else self.fps)

    # ---- controls (called from the event loop) ---------------------------------
    def set_paused(self, paused: bool) -> None:
        if paused == self.paused:
            return
        self.paused = paused
        if paused:
            # Camera off => no evidence => UNKNOWN (the engine stays quiet).
            self.filter = PresenceFilter(self.filter.cfg)
            self.last = None
            self._prev_pose = None
            self._anchor = None
            self.tracker = ActionTracker(self.tracker.cfg)
            self.stop_preview()
            self.on_change(Presence.UNKNOWN)
        self._wake.set()

    def start_preview(self, until: datetime) -> None:
        self.preview_until = until

    def stop_preview(self) -> None:
        self.preview_until = None
        self.preview = None

    def calibrate_seated(self) -> tuple[float, float]:
        """Use the current shoulder height and width as the seated baseline (sit normally).
        Returns (seated_shoulder_y, seated_scale)."""
        pose = self._single_pose()
        ls, rs = pose.kp(KP.LEFT_SHOULDER), pose.kp(KP.RIGHT_SHOULDER)
        if min(ls.score, rs.score) < self.classifier.min_kp_score:
            raise CalibrationError("Không thấy rõ hai vai trong khung hình.")
        y = round((ls.y + rs.y) / 2, 3)
        scale = round(max(math.dist((ls.x, ls.y), (rs.x, rs.y)), 0.05), 3)
        self.classifier = dataclasses.replace(
            self.classifier, seated_shoulder_y=y, seated_scale=scale
        )
        return y, scale

    def _single_pose(self) -> Pose:
        if self.last is None or self.last.observation is None:
            raise CalibrationError("Camera chưa có khung hình.")
        people = [p for p in self.last.poses if p.score >= self.classifier.min_pose_score]
        if len(people) != 1:
            raise CalibrationError("Cần đúng một người trong khung hình.")
        return people[0]

    # ---- thread ------------------------------------------------------------------
    def start(self) -> None:
        self._stop.clear()
        self.status = "starting"
        self._thread = threading.Thread(target=self._loop, name="vision", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._close()
        self.status = "stopped"

    def _loop(self) -> None:
        last_start: float | None = None
        while not self._stop.is_set():
            started = time.monotonic()
            delay = self.period()
            if self.paused:
                self._close()
                self.status, self.actual_fps, last_start = "paused", None, None
                delay = 3600.0  # woken by set_paused / stop
            elif not self._opened and not self._open():
                delay = RETRY_OPEN_S
            else:
                if last_start is not None:
                    self.actual_fps = 1.0 / max(started - last_start, 1e-6)
                last_start = started
                try:
                    self.step()
                    self.status, self.error = "running", None
                except Exception as exc:
                    log.exception("Vision step failed")
                    self.status, self.error = "error", str(exc)
                if self._misses >= REOPEN_AFTER_MISSES:
                    self.status, self.error = "error", "camera returns no frames; reopening"
                    self._close()
            self._wake.wait(max(0.0, delay - (time.monotonic() - started)))
            self._wake.clear()

    def _open(self) -> bool:
        try:
            self.source.open()
        except Exception as exc:
            if self.error != str(exc):
                log.warning("Camera open failed: %s", exc)
            self.status, self.error = "error", str(exc)
            # Keep the filter fed so presence goes stale -> UNKNOWN while the camera is gone.
            before = self.filter.state
            if self.filter.update(None, self.clock()) is not before:
                self.on_change(self.filter.state)
            return False
        self._opened, self._misses = True, 0
        log.info("Camera opened")
        return True

    def _close(self) -> None:
        if self._opened:
            self.source.close()
            self._opened = False
