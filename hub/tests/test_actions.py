from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from desksense.domain.models import Presence, ReminderKind
from desksense.engine.arbiter import ReminderStatus
from desksense.engine.rules import Thresholds
from desksense.service import Hub
from desksense.vision.actions import (
    ActionConfig,
    ActionEvent,
    ActionKind,
    ActionTracker,
    FrameCues,
    cues,
)
from desksense.vision.detector import PresenceDetector
from desksense.vision.pose import KP, Detection, Frame, FrameStats, Keypoint, Pose

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
CFG = ActionConfig()
HIDDEN = Keypoint(0.5, 0.5, 0.0)

# Seated, facing the camera: shoulder width 0.2 => mouth at (0.5, 0.40)
BASE = {
    KP.NOSE: (0.5, 0.35),
    KP.LEFT_EYE: (0.53, 0.32),
    KP.RIGHT_EYE: (0.47, 0.32),
    KP.LEFT_SHOULDER: (0.6, 0.55),
    KP.RIGHT_SHOULDER: (0.4, 0.55),
}


def pose(extra: dict[KP, tuple[float, float]] | None = None) -> Pose:
    kps = [HIDDEN] * len(KP)
    for i, (x, y) in {**BASE, **(extra or {})}.items():
        kps[i] = Keypoint(x, y, 0.9)
    return Pose(tuple(kps), 0.9)


HANDS_DOWN = pose({KP.LEFT_WRIST: (0.65, 0.8), KP.RIGHT_WRIST: (0.35, 0.8)})
HAND_AT_MOUTH = pose({KP.LEFT_WRIST: (0.52, 0.45), KP.RIGHT_WRIST: (0.35, 0.8)})
ARMS_UP = pose({KP.LEFT_WRIST: (0.6, 0.1), KP.RIGHT_WRIST: (0.4, 0.1)})
CUP = Detection("cup", 0.7, (0.45, 0.38, 0.58, 0.5))
CUP_ON_DESK = Detection("cup", 0.7, (0.8, 0.85, 0.9, 0.95))


# ---- per-frame cues ---------------------------------------------------------------
def test_cues_hand_and_container_at_mouth() -> None:
    c = cues(HAND_AT_MOUTH, [CUP], None, T0, CFG)
    assert c is not None
    assert c.hand_at_mouth
    assert c.container_at_mouth
    assert not c.arms_up
    c2 = cues(HANDS_DOWN, [CUP_ON_DESK], None, T0, CFG)
    assert c2 is not None
    assert not c2.hand_at_mouth
    assert not c2.container_at_mouth


def test_cues_arms_up_and_motion() -> None:
    c = cues(ARMS_UP, [], (HANDS_DOWN, T0), T0 + timedelta(seconds=1), CFG)
    assert c is not None
    assert c.arms_up
    assert c.motion is not None
    assert c.motion > CFG.motion_active


def test_cues_need_a_person_with_scale() -> None:
    assert cues(None, [], None, T0, CFG) is None
    assert cues(Pose((HIDDEN,) * len(KP), 0.9), [], None, T0, CFG) is None


# ---- tracker ----------------------------------------------------------------------
def run(tracker: ActionTracker, frames: list[FrameCues | None], step_s: float = 0.25) -> list:
    events = []
    for i, c in enumerate(frames):
        events += tracker.update(c, T0 + timedelta(seconds=i * step_s))
    return events


IDLE = FrameCues(False, False, False, 0.0)
SIP = FrameCues(True, False, False, 0.0)
SIP_CUP = FrameCues(True, True, False, 0.0)
UP = FrameCues(False, False, True, 0.0)
MOVING = FrameCues(False, False, False, 1.0)


def test_drink_with_cup_is_confident_and_fires_on_release() -> None:
    t = ActionTracker()
    events = run(t, [IDLE, SIP, SIP_CUP, SIP, SIP, SIP, SIP, SIP, IDLE] + [IDLE] * 10)
    assert [(e.kind, e.confidence) for e in events] == [(ActionKind.DRINK, 0.9)]


def test_pose_only_drink_has_low_confidence() -> None:
    events = run(ActionTracker(), [SIP] * 8 + [IDLE] * 10)
    assert [(e.kind, e.confidence) for e in events] == [(ActionKind.DRINK, 0.5)]


def test_touching_face_briefly_or_chin_rest_is_not_drinking() -> None:
    assert run(ActionTracker(), [SIP, SIP] + [IDLE] * 10) == []  # 0.25 s
    assert run(ActionTracker(), [SIP] * 120 + [IDLE] * 10) == []  # 30 s chin rest


def test_drink_tolerates_keypoint_flicker_and_has_cooldown() -> None:
    t = ActionTracker()
    sip = [SIP_CUP] * 4 + [IDLE] * 2 + [SIP_CUP] * 4 + [IDLE] * 10  # 0.5 s dropout
    assert len(run(t, sip)) == 1
    later = [e for i, c in enumerate(sip) for e in t.update(c, T0 + timedelta(seconds=30 + i / 4))]
    assert later == []  # same minute: cooldown


def test_stretch_after_three_seconds_once() -> None:
    events = run(ActionTracker(), [UP] * 30, step_s=0.25)  # 7.5 s of arms up
    assert [e.kind for e in events] == [ActionKind.STRETCH]


def test_exercise_needs_sustained_motion() -> None:
    assert run(ActionTracker(), [MOVING] * 10, step_s=1) == []  # 9 s
    events = run(ActionTracker(), [MOVING] * 20, step_s=1)
    assert [e.kind for e in events] == [ActionKind.EXERCISE]


# ---- hub policy -------------------------------------------------------------------
class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


def hub_with_reminder(kind: ReminderKind) -> tuple[Hub, Clock]:
    clock = Clock()
    never = 10_000.0  # only the reminder under test becomes due
    th = Thresholds(
        max_seated_minutes=never if kind is ReminderKind.HYDRATE else 50,
        hydrate_every_minutes=never if kind is ReminderKind.MOVE else 60,
    )
    hub = Hub(thresholds=th, clock=clock)
    hub.set_presence(Presence.SITTING, "vision")
    clock.now += timedelta(minutes=61)
    hub.tick()
    assert hub.arbiter.active is not None
    assert hub.arbiter.active.reminder.kind is kind
    return hub, clock


def event(kind: ActionKind, conf: float = 0.9) -> ActionEvent:
    return ActionEvent(kind, T0, conf, "test")


def test_confident_drink_confirms_hydrate_reminder() -> None:
    hub, clock = hub_with_reminder(ReminderKind.HYDRATE)
    record = hub.arbiter.active
    hub.on_action(event(ActionKind.DRINK))
    assert record is not None
    assert record.status is ReminderStatus.DONE
    assert hub.last_hydrate_at == clock.now
    assert hub.last_action is not None
    assert hub.last_action.confirmed is ReminderKind.HYDRATE


def test_pose_only_drink_is_not_counted() -> None:
    hub, _ = hub_with_reminder(ReminderKind.HYDRATE)
    hub.on_action(event(ActionKind.DRINK, 0.5))
    assert hub.arbiter.active is not None
    assert hub.last_action is not None
    assert not hub.last_action.counted


def test_drink_without_reminder_resets_hydration_timer() -> None:
    clock = Clock()
    hub = Hub(clock=clock)
    hub.set_presence(Presence.SITTING, "vision")
    clock.now += timedelta(minutes=30)
    hub.on_action(event(ActionKind.DRINK))
    assert hub.last_hydrate_at == clock.now


def test_stretch_confirms_move_reminder_but_alone_is_not_a_break() -> None:
    hub, clock = hub_with_reminder(ReminderKind.MOVE)
    hub.on_action(event(ActionKind.STRETCH))
    assert hub.last_action is not None
    assert hub.last_action.confirmed is ReminderKind.MOVE
    assert hub.seated_minutes(clock.now) == 0

    clock.now += timedelta(minutes=10)
    hub.on_action(event(ActionKind.STRETCH))  # no reminder showing
    assert hub.seated_minutes(clock.now) == 10
    hub.on_action(event(ActionKind.EXERCISE))  # real movement counts as a break
    assert hub.seated_minutes(clock.now) == 0


# ---- detector integration ---------------------------------------------------------
OK = FrameStats(mean=120, std=40)


class Source:
    def open(self) -> None: ...
    def close(self) -> None: ...
    def read(self) -> Frame | None:
        return Frame(T0, b"", OK)


class Script:
    def __init__(self, poses: list[Pose]) -> None:
        self.poses = poses
        self.i = 0

    def estimate(self, frame: Frame) -> list[Pose]:
        p = self.poses[min(self.i, len(self.poses) - 1)]
        self.i += 1
        return [p]


class Cups:
    def __init__(self) -> None:
        self.calls = 0

    def detect(self, frame: Frame) -> list[Detection]:
        self.calls += 1
        return [CUP]


def test_detector_runs_object_model_only_at_mouth_and_bursts() -> None:
    clock = Clock()
    seen: list[ActionEvent] = []
    script = Script([HANDS_DOWN] * 4 + [HAND_AT_MOUTH] * 10 + [HANDS_DOWN] * 20)
    cups = Cups()
    det = PresenceDetector(
        Source(), script, lambda p: None, clock=clock, on_action=seen.append, objects=cups
    )
    assert det.period() == 1.0
    for _ in range(34):
        det.step()
        if det.period() < 1.0:
            assert det.burst_until is not None
        clock.now += timedelta(seconds=det.period())
    assert cups.calls == 10  # only the hand-at-mouth frames
    assert [(e.kind, e.confidence) for e in seen] == [(ActionKind.DRINK, 0.9)]
    assert list(det.recent_actions) == seen


OBJECTS = Path(__file__).parents[1] / "models" / "efficientdet_lite0.tflite"


@pytest.mark.skipif(not OBJECTS.is_file(), reason="run `make vision-model`")
def test_efficientdet_loads_labels_and_finds_no_cup_in_noise() -> None:
    import numpy as np  # noqa: PLC0415

    from desksense.vision.objects import EfficientDetDetector  # noqa: PLC0415

    det = EfficientDetDetector(OBJECTS)
    assert det.labels[46] == "cup"
    pixels = np.random.default_rng(0).integers(60, 200, size=(480, 640, 3), dtype=np.uint8)
    assert det.detect(Frame(T0, pixels, OK)) == []


# ---- real-world regressions (Pi, 2026-12-06) --------------------------------------
LOST = Pose((Keypoint(0.5, 0.3, 0.1),) * len(KP), 0.2)  # cup hides the face: "no person"
# Arms raised: wrists out of the top of the frame, elbows high, shoulders shrugged up a lot.
SHRUG_ARMS_UP = Pose(
    tuple(
        {
            KP.NOSE: Keypoint(0.5, 0.2, 0.9),
            KP.LEFT_SHOULDER: Keypoint(0.6, 0.3, 0.9),
            KP.RIGHT_SHOULDER: Keypoint(0.4, 0.3, 0.9),
            KP.LEFT_ELBOW: Keypoint(0.65, 0.12, 0.9),
            KP.RIGHT_ELBOW: Keypoint(0.35, 0.12, 0.9),
        }.get(KP(i), HIDDEN)
        for i in range(len(KP))
    ),
    0.9,
)


def drive(poses: list[Pose], objects: Cups | None = None) -> tuple[PresenceDetector, list, list]:
    clock = Clock()
    presence: list[Presence] = []
    actions: list[ActionEvent] = []
    det = PresenceDetector(
        Source(),
        Script(poses),
        presence.append,
        clock=clock,
        on_action=actions.append,
        objects=objects,
    )
    for _ in range(len(poses) + 20):
        det.step()
        clock.now += timedelta(seconds=det.period())
    return det, presence, actions


def test_drinking_that_hides_the_face_is_detected_and_keeps_sitting() -> None:
    poses = [HANDS_DOWN] * 12 + [LOST] * 12 + [HANDS_DOWN] * 4
    _, presence, actions = drive(poses, Cups())
    assert presence == [Presence.SITTING]  # never flipped to away/unknown
    assert [(a.kind, a.confidence) for a in actions] == [(ActionKind.DRINK, 0.9)]


def test_without_a_cup_a_vanished_face_is_not_a_drink() -> None:
    class NoCups(Cups):
        def detect(self, frame: Frame) -> list[Detection]:
            self.calls += 1
            return []

    cups = NoCups()
    _, _, actions = drive([HANDS_DOWN] * 12 + [LOST] * 12 + [HANDS_DOWN] * 4, cups)
    assert cups.calls > 0  # looked for a cup while the face was hidden
    assert actions == []


def test_raising_arms_is_a_stretch_not_standing_up() -> None:
    _, presence, actions = drive([HANDS_DOWN] * 12 + [SHRUG_ARMS_UP] * 40 + [HANDS_DOWN] * 4)
    assert presence == [Presence.SITTING]
    assert [a.kind for a in actions] == [ActionKind.STRETCH]


# ---- palm detector (drinking from a cup seen end-on, Pi 2026-12-06) -----------------
PALM_AT_MOUTH = Detection("hand", 0.84, (0.42, 0.33, 0.58, 0.49))
PALM_ON_DESK = Detection("hand", 0.9, (0.6, 0.8, 0.75, 0.95))


class Palms:
    """Hand detector stub: a palm over the mouth while the scripted pose is LOST."""

    def __init__(self, script: Script) -> None:
        self.script = script

    def detect(self, frame: Frame) -> list[Detection]:
        current = self.script.poses[min(self.script.i - 1, len(self.script.poses) - 1)]
        return [PALM_AT_MOUTH] if current is LOST else [PALM_ON_DESK]


def drive_with_hands(poses: list[Pose]) -> tuple[list[Presence], list[ActionEvent]]:
    clock = Clock()
    presence: list[Presence] = []
    actions: list[ActionEvent] = []
    script = Script(poses)
    det = PresenceDetector(
        Source(),
        script,
        presence.append,
        clock=clock,
        on_action=actions.append,
        hands=Palms(script),
    )
    for _ in range(len(poses) + 20):
        det.step()
        clock.now += timedelta(seconds=det.period())
    return presence, actions


def test_palm_over_hidden_face_is_a_confident_drink() -> None:
    presence, actions = drive_with_hands([HANDS_DOWN] * 12 + [LOST] * 20 + [HANDS_DOWN] * 4)
    assert presence == [Presence.SITTING]
    assert [(a.kind, a.confidence) for a in actions] == [(ActionKind.DRINK, 0.85)]


def test_palm_at_visible_face_is_only_a_possible_drink() -> None:
    c = cues(HANDS_DOWN, [PALM_AT_MOUTH], None, T0, CFG)
    assert c is not None
    assert c.palm_at_mouth
    assert not c.face_hidden
    events = run(ActionTracker(), [c] * 12 + [IDLE] * 12)
    assert [(e.kind, e.confidence) for e in events] == [(ActionKind.DRINK, 0.5)]


def test_tipping_a_cup_with_raised_elbows_is_not_a_stretch() -> None:
    palm = Detection("hand", 0.84, (0.42, 0.18, 0.58, 0.32))  # this pose's mouth: (0.5, 0.25)
    assert cues(SHRUG_ARMS_UP, [], None, T0, CFG).arms_up  # type: ignore[union-attr]
    c = cues(SHRUG_ARMS_UP, [palm], None, T0, CFG)
    assert c is not None
    assert c.drinking
    assert not c.arms_up


def test_palm_decoding_and_nms() -> None:
    import numpy as np  # noqa: PLC0415

    from desksense.vision.hands import ANCHORS, decode  # noqa: PLC0415
    from desksense.vision.movenet import Letterbox  # noqa: PLC0415

    assert len(ANCHORS) == 2016
    raw = np.zeros((2016, 18), np.float32)
    raw[:, 2:4] = 0.2 * 192  # 0.2 wide boxes centred on their anchors
    logits = np.full(2016, -10.0, np.float32)
    i = 24 * 12 * 2 + 12 * 2  # stride-8 cell (12, 12): centre of the square
    logits[i], logits[i + 1] = 3.0, 2.5  # two overlapping boxes => one hand after NMS
    hands = decode(raw, logits, Letterbox(640, 480), min_score=0.6)
    assert len(hands) == 1
    x0, _, x1, _ = hands[0].box
    assert abs((x0 + x1) / 2 - 0.5208) < 0.01  # anchor x 12.5/24, unchanged by the letterbox
    assert hands[0].label == "hand"


PALMS = Path(__file__).parents[1] / "models" / "palm_detection_lite.tflite"


@pytest.mark.skipif(not PALMS.is_file(), reason="run `make vision-model`")
def test_palm_detector_finds_no_hand_in_noise() -> None:
    import numpy as np  # noqa: PLC0415

    from desksense.vision.hands import PalmDetector  # noqa: PLC0415

    pixels = np.random.default_rng(0).integers(60, 200, size=(480, 640, 3), dtype=np.uint8)
    assert PalmDetector(PALMS).detect(Frame(T0, pixels, OK)) == []
