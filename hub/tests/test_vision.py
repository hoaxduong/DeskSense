from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from desksense.domain.models import Presence
from desksense.vision.classify import ClassifierConfig, Observation, classify
from desksense.vision.detector import CalibrationError, PresenceDetector
from desksense.vision.movenet import Letterbox, decode
from desksense.vision.pose import KP, Frame, FrameStats, Keypoint, Pose
from desksense.vision.presence_filter import PresenceFilter

T0 = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
OK = FrameStats(mean=120, std=40)
HIDDEN = Keypoint(0.5, 0.5, 0.0)


def pose(points: dict[KP, tuple[float, float]], score: float = 0.9) -> Pose:
    kps = [HIDDEN] * len(KP)
    for i, (x, y) in points.items():
        kps[i] = Keypoint(x, y, 0.9)
    return Pose(tuple(kps), score)


SEATED = pose({KP.NOSE: (0.5, 0.35), KP.LEFT_SHOULDER: (0.6, 0.55), KP.RIGHT_SHOULDER: (0.4, 0.55)})
STANDING = pose(
    {KP.NOSE: (0.5, 0.05), KP.LEFT_SHOULDER: (0.6, 0.25), KP.RIGHT_SHOULDER: (0.4, 0.25)}
)


# ---- classify ---------------------------------------------------------------
def test_seated_shoulders_on_baseline_is_sitting() -> None:
    obs = classify([SEATED], OK)
    assert obs.presence is Presence.SITTING
    assert obs.confidence >= 0.5


def test_raised_shoulders_is_standing() -> None:
    assert classify([STANDING], OK).presence is Presence.STANDING


def test_vertical_thigh_does_not_override_seated_shoulders() -> None:
    p = pose(
        {
            KP.LEFT_SHOULDER: (0.6, 0.5),
            KP.RIGHT_SHOULDER: (0.4, 0.5),
            KP.LEFT_HIP: (0.58, 0.7),
            KP.LEFT_KNEE: (0.58, 0.84),
            KP.LEFT_ANKLE: (0.58, 0.98),
        }
    )
    assert classify([p], OK).presence is Presence.SITTING


@pytest.mark.parametrize(
    ("ankle", "expected"),
    [
        ((0.58, 0.9), Presence.STANDING),
        ((0.83, 0.9), Presence.UNKNOWN),
        ((0.58, 1.1), Presence.UNKNOWN),
        (None, Presence.UNKNOWN),
    ],
)
def test_cropped_upper_body_needs_a_visible_extended_leg(
    ankle: tuple[float, float] | None, expected: Presence
) -> None:
    joints = {KP.LEFT_HIP: (0.58, 0.5), KP.LEFT_KNEE: (0.58, 0.7)}
    if ankle is not None:
        joints[KP.LEFT_ANKLE] = ankle
    assert classify([pose(joints)], OK).presence is expected


def test_empty_frame_is_away() -> None:
    assert classify([], OK).presence is Presence.AWAY


def test_dark_covered_or_crowded_is_unknown() -> None:
    assert classify([SEATED], FrameStats(mean=5, std=2)).presence is Presence.UNKNOWN
    assert classify([], FrameStats(mean=80, std=1)).presence is Presence.UNKNOWN
    assert classify([SEATED, STANDING], OK).presence is Presence.UNKNOWN


def test_no_shoulders_is_unknown() -> None:
    assert classify([pose({KP.NOSE: (0.5, 0.4)})], OK).presence is Presence.UNKNOWN


# ---- filter -----------------------------------------------------------------
def obs(p: Presence, conf: float = 0.9) -> Observation:
    return Observation(p, conf, "test")


def feed(f: PresenceFilter, p: Presence, seconds: int, conf: float = 0.9) -> Presence:
    state = f.state
    for s in range(seconds + 1):
        state = f.update(obs(p, conf), T0 + timedelta(seconds=s))
    return state


def test_filter_needs_dwell_before_switching() -> None:
    f = PresenceFilter()
    assert feed(f, Presence.SITTING, 9) is Presence.UNKNOWN
    assert f.update(obs(Presence.SITTING), T0 + timedelta(seconds=10)) is Presence.SITTING


def test_brief_absence_does_not_count_as_away() -> None:
    f = PresenceFilter(initial=Presence.SITTING)
    assert feed(f, Presence.AWAY, 30) is Presence.SITTING  # leaned out of view for 30 s


def test_noisy_frames_do_not_block_a_change() -> None:
    f = PresenceFilter()
    noisy = [Presence.SITTING, Presence.SITTING, Presence.UNKNOWN, Presence.SITTING, Presence.AWAY]
    states = [f.update(obs(noisy[s % 5]), T0 + timedelta(seconds=s)) for s in range(11)]
    assert states[-1] is Presence.SITTING  # 60% sitting over 10 s is enough
    assert states[9] is Presence.UNKNOWN  # but not before the window is covered


def test_mostly_noise_does_not_switch() -> None:
    f = PresenceFilter()
    mixed = [Presence.SITTING, Presence.UNKNOWN]  # 50 %
    for s in range(30):
        f.update(obs(mixed[s % 2]), T0 + timedelta(seconds=s))
    assert f.state is Presence.UNKNOWN


def test_hold_keeps_state_and_is_not_stale() -> None:
    f = PresenceFilter(initial=Presence.SITTING)
    for s in range(40):
        assert f.hold(T0 + timedelta(seconds=s)) is Presence.SITTING
    assert f.update(None, T0 + timedelta(seconds=45)) is Presence.SITTING


def test_low_confidence_counts_as_unknown() -> None:
    f = PresenceFilter(initial=Presence.SITTING)
    assert feed(f, Presence.STANDING, 40, conf=0.2) is Presence.UNKNOWN


def test_no_frames_goes_stale_to_unknown() -> None:
    f = PresenceFilter(initial=Presence.SITTING)
    f.update(obs(Presence.SITTING), T0)
    assert f.update(None, T0 + timedelta(seconds=5)) is Presence.SITTING
    assert f.update(None, T0 + timedelta(seconds=15)) is Presence.UNKNOWN


# ---- detector ---------------------------------------------------------------
class FakeSource:
    def __init__(self) -> None:
        self.opened = False

    def open(self) -> None:
        self.opened = True

    def read(self) -> Frame | None:
        return Frame(T0, pixels=b"", stats=OK)

    def close(self) -> None:
        self.opened = False


class FakeEstimator:
    def __init__(self) -> None:
        self.poses = [SEATED]

    def estimate(self, frame: Frame) -> list[Pose]:
        return self.poses


def test_detector_reports_changes_only() -> None:
    now = [T0]
    changes: list[Presence] = []
    est = FakeEstimator()
    det = PresenceDetector(FakeSource(), est, changes.append, clock=lambda: now[0])

    for s in range(0, 30):
        now[0] = T0 + timedelta(seconds=s)
        det.step()
    assert changes == [Presence.SITTING]

    est.poses = [STANDING]
    for s in range(30, 45):
        now[0] = T0 + timedelta(seconds=s)
        det.step()
    assert changes == [Presence.SITTING, Presence.STANDING]


def test_pause_reports_unknown_and_calibration_uses_shoulders() -> None:
    now = [T0]
    changes: list[Presence] = []
    det = PresenceDetector(FakeSource(), FakeEstimator(), changes.append, clock=lambda: now[0])
    for s in range(12):
        now[0] = T0 + timedelta(seconds=s)
        det.step()
    assert det.calibrate_seated() == (0.55, 0.2)

    det.set_paused(True)
    assert changes[-1] is Presence.UNKNOWN
    assert det.filter.state is Presence.UNKNOWN
    assert det.last is None


def test_calibration_needs_one_visible_person() -> None:
    det = PresenceDetector(FakeSource(), FakeEstimator(), lambda p: None)
    with pytest.raises(CalibrationError):
        det.calibrate_seated()


# ---- MoveNet decoding (pure) ---------------------------------------------------
def test_letterbox_maps_square_coords_back_to_frame() -> None:
    box = Letterbox(640, 480)  # padded to 640x640, 80 px bars top and bottom
    assert box.to_frame(0.5, 0.5) == (0.5, 0.5)
    x, y = box.to_frame(0.0, 80 / 640)
    assert (x, y) == (0.0, 0.0)
    pose_ = decode([[0.5, 0.5, 0.9]] * 17, box)
    assert pose_.score == 0.9


MODEL = Path(__file__).parents[1] / "models" / "movenet_singlepose_lightning_int8.tflite"


@pytest.mark.skipif(not MODEL.is_file(), reason="run `make vision-model`")
def test_movenet_on_empty_scene_is_away() -> None:
    import numpy as np  # noqa: PLC0415

    from desksense.vision.movenet import MoveNetEstimator  # noqa: PLC0415

    rng = np.random.default_rng(0)
    pixels = rng.integers(60, 200, size=(480, 640, 3), dtype=np.uint8)  # textured, no person
    poses = MoveNetEstimator(MODEL).estimate(Frame(T0, pixels, OK))
    assert len(poses) == 1
    assert classify(poses, OK).presence is Presence.AWAY


def test_calibrated_scale_keeps_angled_camera_from_reading_standing() -> None:
    # Camera at an angle: shoulders look narrow (0.06 apart) and sit a bit above the line.
    angled = pose(
        {KP.NOSE: (0.5, 0.3), KP.LEFT_SHOULDER: (0.53, 0.47), KP.RIGHT_SHOULDER: (0.47, 0.47)}
    )
    assert classify([angled], OK).presence is Presence.STANDING  # 0.08 / 0.06 => "rise" 1.3
    calibrated = ClassifierConfig(seated_shoulder_y=0.5, seated_scale=0.2)
    assert classify([angled], OK, calibrated).presence is Presence.SITTING


def test_one_visible_shoulder_is_enough() -> None:
    one = pose(
        {KP.LEFT_EYE: (0.53, 0.32), KP.RIGHT_EYE: (0.47, 0.32), KP.LEFT_SHOULDER: (0.6, 0.55)}
    )
    o = classify([one], OK)
    assert o.presence is Presence.SITTING
    assert "one shoulder" in o.reason
