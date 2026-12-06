"""Action recognition from keypoints (+ optional object detections): drinking, stretching,
exercising in place.

A hand or cup in front of the face degrades the pose (MoveNet may lose the person entirely), so
the mouth position and scale of the last clear frame (`Anchor`) are reused for a few seconds,
and a cup at that position counts as drinking even if the hand is not seen.
Pure stdlib; fed one frame at a time by PresenceDetector.

Per frame, `cues()` turns geometry into booleans, all scaled by the user's shoulder width so
they do not depend on how far the user sits from the camera:
- hand_at_mouth: a wrist close to the mouth (mouth ~ just below the nose)
- container_at_mouth: a cup / bottle / glass box at the mouth (object detector)
- arms_up: both wrists above the nose, or one well above the head (overhead stretch)
- motion: how much the upper body moved since the last frame, per second

`ActionTracker` turns cues over time into events:
- DRINK: something at the mouth (wrist, palm from the hand detector, or a cup) for 1.5-20 s
  (shorter = touching the face, longer = chin rest or a phone call). Confidence 0.9 with a cup
  seen at the mouth, 0.85 with a palm over the mouth while the face is hidden (the cup covers
  it), else 0.5 (hand near a visible face: could be resting the chin).
- STRETCH: arms up for 3 s.
- EXERCISE: upper body actively moving for 15 s out of the last 30 s.
Each kind has a cooldown so one action yields one event.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from desksense.vision.pose import KP, Detection, Keypoint, Pose

CONTAINERS = frozenset({"cup", "bottle", "wine glass"})
UPPER_BODY = (
    KP.NOSE,
    KP.LEFT_EYE,
    KP.RIGHT_EYE,
    KP.LEFT_SHOULDER,
    KP.RIGHT_SHOULDER,
    KP.LEFT_ELBOW,
    KP.RIGHT_ELBOW,
    KP.LEFT_WRIST,
    KP.RIGHT_WRIST,
)


class ActionKind(StrEnum):
    DRINK = "drink"
    STRETCH = "stretch"
    EXERCISE = "exercise"


@dataclass(frozen=True, slots=True)
class ActionEvent:
    kind: ActionKind
    at: datetime
    confidence: float
    reason: str


@dataclass(frozen=True, slots=True)
class FrameCues:
    hand_at_mouth: bool  # a wrist keypoint at the mouth
    container_at_mouth: bool
    arms_up: bool
    motion: float | None  # shoulder widths per second; None = no previous frame
    palm_at_mouth: bool = False  # a palm (hand detector) over the mouth
    face_hidden: bool = False  # nose and eyes not visible (something in front of the face)

    @property
    def drinking(self) -> bool:
        """A cup or palm at the mouth counts even when the wrist is not visible."""
        return self.hand_at_mouth or self.container_at_mouth or self.palm_at_mouth

    @property
    def in_action(self) -> bool:
        """Body pose is distorted by an action: do not read sitting/standing from it."""
        return self.drinking or self.arms_up


@dataclass(frozen=True, slots=True)
class ActionConfig:
    min_kp_score: float = 0.3
    mouth_below_nose: float = 0.25  # mouth = nose + this * shoulder width, downwards
    mouth_radius: float = 0.9  # wrist within this many shoulder widths of the mouth
    container_score: float = 0.35
    container_radius: float = 0.5  # container box within this of the mouth
    hand_score: float = 0.6
    hand_radius: float = 0.3  # palm box within this many shoulder widths of the mouth
    one_arm_above_head: float = 0.5  # single wrist this far above the nose = stretch
    elbow_above_shoulder: float = 0.2  # both elbows this far above the shoulders = arms up
    anchor_for: timedelta = timedelta(seconds=10)  # how long a clear frame's mouth is reused
    drink_min: timedelta = timedelta(seconds=1.5)
    drink_max: timedelta = timedelta(seconds=20)
    drink_gap: timedelta = timedelta(seconds=2)  # tolerated dropout inside one sip
    drink_cooldown: timedelta = timedelta(minutes=2)
    stretch_min: timedelta = timedelta(seconds=3)
    stretch_cooldown: timedelta = timedelta(minutes=5)
    motion_active: float = 0.25
    exercise_window: timedelta = timedelta(seconds=30)
    exercise_min_active: timedelta = timedelta(seconds=15)
    exercise_cooldown: timedelta = timedelta(minutes=5)


def _ok(k: Keypoint, cfg: ActionConfig) -> bool:
    return k.score >= cfg.min_kp_score


def shoulder_width(pose: Pose, cfg: ActionConfig) -> float | None:
    ls, rs = pose.kp(KP.LEFT_SHOULDER), pose.kp(KP.RIGHT_SHOULDER)
    if _ok(ls, cfg) and _ok(rs, cfg):
        return max(math.dist((ls.x, ls.y), (rs.x, rs.y)), 0.05)
    le, re = pose.kp(KP.LEFT_EYE), pose.kp(KP.RIGHT_EYE)
    if _ok(le, cfg) and _ok(re, cfg):  # shoulders hidden: eyes are ~1/3 shoulder width apart
        return max(3 * math.dist((le.x, le.y), (re.x, re.y)), 0.05)
    return None


def mouth_point(pose: Pose, sw: float, cfg: ActionConfig) -> tuple[float, float] | None:
    nose = pose.kp(KP.NOSE)
    return (nose.x, nose.y + cfg.mouth_below_nose * sw) if _ok(nose, cfg) else None


def _box_distance(box: tuple[float, float, float, float], p: tuple[float, float]) -> float:
    x0, y0, x1, y1 = box
    dx = max(x0 - p[0], 0.0, p[0] - x1)
    dy = max(y0 - p[1], 0.0, p[1] - y1)
    return math.hypot(dx, dy)


@dataclass(frozen=True, slots=True)
class Anchor:
    """Mouth position and scale from the last clear frame. While a hand or cup covers the face
    the pose degrades (MoveNet may lose the person entirely), so cues fall back to this."""

    mouth: tuple[float, float]
    sw: float
    at: datetime


def anchor_from(pose: Pose, now: datetime, cfg: ActionConfig) -> Anchor | None:
    ls, rs = pose.kp(KP.LEFT_SHOULDER), pose.kp(KP.RIGHT_SHOULDER)
    if not (_ok(ls, cfg) and _ok(rs, cfg)) or (sw := shoulder_width(pose, cfg)) is None:
        return None
    mouth = mouth_point(pose, sw, cfg)
    return Anchor(mouth, sw, now) if mouth is not None else None


def cues(  # noqa: PLR0913
    pose: Pose | None,
    detections: list[Detection],
    prev: tuple[Pose, datetime] | None,
    now: datetime,
    cfg: ActionConfig,
    *,
    anchor: Anchor | None = None,
) -> FrameCues | None:
    """None = no usable person: no scale from this pose and no recent anchor."""
    sw = shoulder_width(pose, cfg) if pose is not None else None
    sw = sw if sw is not None else (anchor.sw if anchor else None)
    if sw is None:
        return None
    mouth = (mouth_point(pose, sw, cfg) if pose is not None else None) or (
        anchor.mouth if anchor else None
    )
    wrists = (
        [w for w in (pose.kp(KP.LEFT_WRIST), pose.kp(KP.RIGHT_WRIST)) if _ok(w, cfg)]
        if pose is not None
        else []
    )

    hand_at_mouth = mouth is not None and any(
        math.dist((w.x, w.y), mouth) <= cfg.mouth_radius * sw for w in wrists
    )
    container_at_mouth = mouth is not None and any(
        d.label in CONTAINERS
        and d.score >= cfg.container_score
        and _box_distance(d.box, mouth) <= cfg.container_radius * sw
        for d in detections
    )
    palm_at_mouth = mouth is not None and any(
        d.label == "hand"
        and d.score >= cfg.hand_score
        and _box_distance(d.box, mouth) <= cfg.hand_radius * sw
        for d in detections
    )
    face = [pose.kp(i) for i in (KP.NOSE, KP.LEFT_EYE, KP.RIGHT_EYE)] if pose is not None else []
    face_hidden = not any(_ok(k, cfg) for k in face)
    drinking = hand_at_mouth or container_at_mouth or palm_at_mouth
    # Tipping a cup raises the elbow: not a stretch while something is at the mouth.
    arms_up = pose is not None and not drinking and _arms_up(pose, wrists, sw, cfg)
    motion = _motion(pose, prev, now, sw, cfg) if pose is not None else None
    return FrameCues(hand_at_mouth, container_at_mouth, arms_up, motion, palm_at_mouth, face_hidden)


def _arms_up(pose: Pose, wrists: list[Keypoint], sw: float, cfg: ActionConfig) -> bool:
    nose = pose.kp(KP.NOSE)
    if _ok(nose, cfg) and wrists:
        above = [nose.y - w.y for w in wrists]  # > 0: wrist above the nose
        if (len(above) == 2 and min(above) > 0) or max(above) > cfg.one_arm_above_head * sw:
            return True
    # Hands raised high often leave the top of the frame: elbows above the shoulders also count.
    pairs = ((KP.LEFT_ELBOW, KP.LEFT_SHOULDER), (KP.RIGHT_ELBOW, KP.RIGHT_SHOULDER))
    raised = [
        s.y - e.y
        for e, s in ((pose.kp(a), pose.kp(b)) for a, b in pairs)
        if _ok(e, cfg) and _ok(s, cfg)
    ]
    return len(raised) == 2 and min(raised) > cfg.elbow_above_shoulder * sw


def _motion(
    pose: Pose, prev: tuple[Pose, datetime] | None, now: datetime, sw: float, cfg: ActionConfig
) -> float | None:
    if prev is None:
        return None
    prev_pose, prev_at = prev
    dt = (now - prev_at).total_seconds()
    moves = [
        math.dist((a.x, a.y), (b.x, b.y))
        for a, b in ((pose.kp(i), prev_pose.kp(i)) for i in UPPER_BODY)
        if _ok(a, cfg) and _ok(b, cfg)
    ]
    return sum(moves) / len(moves) / sw / dt if dt > 0 and moves else None


class ActionTracker:
    def __init__(self, cfg: ActionConfig | None = None) -> None:
        self.cfg = cfg or ActionConfig()
        self.last: FrameCues | None = None
        self._drink_start: datetime | None = None
        self._drink_last_seen: datetime | None = None
        self._drink_container = False
        self._drink_covered = False  # palm over the mouth while the face was hidden
        self._stretch_start: datetime | None = None
        self._stretch_fired = False
        self._active: deque[tuple[datetime, float]] = deque()  # (at, active seconds)
        self._last_at: datetime | None = None
        self._last_event: dict[ActionKind, datetime] = {}

    @property
    def busy(self) -> bool:
        """Something may be happening: the detector samples faster (burst) meanwhile."""
        c = self.last
        moving = c is not None and c.motion is not None and c.motion >= self.cfg.motion_active
        return (
            self._drink_start is not None
            or self._stretch_start is not None
            or moving
            or (c is not None and c.in_action)
        )

    def update(self, c: FrameCues | None, now: datetime) -> list[ActionEvent]:
        self.last = c
        # Capped: after a pause or camera gap, one long interval must not count as activity.
        dt = min((now - self._last_at).total_seconds(), 2.0) if self._last_at else 0.0
        self._last_at = now
        out: list[ActionEvent] = []
        out += self._drink(c, now)
        out += self._stretch(c, now)
        out += self._exercise(c, now, dt)
        return out

    def _cooled(self, kind: ActionKind, now: datetime, cooldown: timedelta) -> bool:
        last = self._last_event.get(kind)
        return last is None or now - last >= cooldown

    def _emit(self, kind: ActionKind, now: datetime, conf: float, why: str) -> ActionEvent:
        self._last_event[kind] = now
        return ActionEvent(kind, now, conf, why)

    def _drink(self, c: FrameCues | None, now: datetime) -> list[ActionEvent]:
        cfg = self.cfg
        if c is not None and c.drinking:
            if self._drink_start is None:
                self._drink_start, self._drink_container, self._drink_covered = now, False, False
            self._drink_last_seen = now
            self._drink_container |= c.container_at_mouth
            self._drink_covered |= c.palm_at_mouth and c.face_hidden
            return []
        if self._drink_start is None or self._drink_last_seen is None:
            return []
        if now - self._drink_last_seen < cfg.drink_gap:
            return []  # short dropout (occlusion, keypoint flicker): same sip
        start, end = self._drink_start, self._drink_last_seen
        container, covered = self._drink_container, self._drink_covered
        self._drink_start = self._drink_last_seen = None
        held = end - start
        if not (cfg.drink_min <= held <= cfg.drink_max) or not self._cooled(
            ActionKind.DRINK, now, cfg.drink_cooldown
        ):
            return []
        secs = held.total_seconds()
        if container:
            conf, why = 0.9, f"cốc/chai ở miệng {secs:.0f} s"
        elif covered:
            conf, why = 0.85, f"bàn tay che miệng, mặt bị che {secs:.0f} s"
        else:
            conf, why = 0.5, f"tay ở miệng {secs:.0f} s, mặt vẫn thấy rõ"
        return [self._emit(ActionKind.DRINK, now, conf, why)]

    def _stretch(self, c: FrameCues | None, now: datetime) -> list[ActionEvent]:
        cfg = self.cfg
        if c is None or not c.arms_up:
            self._stretch_start, self._stretch_fired = None, False
            return []
        if self._stretch_start is None:
            self._stretch_start = now
        held = now - self._stretch_start
        if (
            not self._stretch_fired
            and held >= cfg.stretch_min
            and self._cooled(ActionKind.STRETCH, now, cfg.stretch_cooldown)
        ):
            self._stretch_fired = True
            secs = held.total_seconds()
            return [self._emit(ActionKind.STRETCH, now, 0.9, f"giơ tay qua đầu {secs:.0f} s")]
        return []

    def _exercise(self, c: FrameCues | None, now: datetime, dt: float) -> list[ActionEvent]:
        cfg = self.cfg
        active = c is not None and c.motion is not None and c.motion >= cfg.motion_active
        self._active.append((now, dt if active else 0.0))
        while self._active and now - self._active[0][0] > cfg.exercise_window:
            self._active.popleft()
        total = sum(s for _, s in self._active)
        if total >= cfg.exercise_min_active.total_seconds() and self._cooled(
            ActionKind.EXERCISE, now, cfg.exercise_cooldown
        ):
            self._active.clear()
            return [self._emit(ActionKind.EXERCISE, now, 0.8, f"vận động {total:.0f} s / 30 s")]
        return []
