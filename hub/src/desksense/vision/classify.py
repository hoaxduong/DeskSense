"""Single-frame classification: poses + frame stats -> Observation (label, confidence, why).

Geometry assumes a desk webcam looking at the upper body. The main signal is how high the
shoulders sit in the frame compared with a calibrated seated baseline: standing up lifts them
by roughly a torso length (often out of the top of the frame). When hips and knees are visible,
a vertical thigh is extra evidence for standing.

The thresholds are provisional: tune them on the (local, uncommitted) evaluation dataset.
The rule from ADR 0002 / the engine still holds: when in doubt, say UNKNOWN.
"""

from __future__ import annotations

from dataclasses import dataclass

from desksense.domain.models import Presence
from desksense.vision.pose import KP, FrameStats, Keypoint, Pose


@dataclass(frozen=True, slots=True)
class Observation:
    presence: Presence
    confidence: float  # 0..1
    reason: str  # short diagnostic, never contains image data


@dataclass(frozen=True, slots=True)
class ClassifierConfig:
    min_kp_score: float = 0.3  # keypoint counts as visible above this
    min_pose_score: float = 0.3  # person counts as detected above this
    # Normalised shoulder y (0 = top) when the user sits normally. Calibrate per desk.
    seated_shoulder_y: float = 0.55
    # Shoulders this many shoulder-widths above the seated line => standing.
    standing_rise: float = 1.0
    # Image too dark or flat (lens covered) => UNKNOWN.
    min_mean_brightness: float = 25.0
    min_brightness_std: float = 8.0


def _visible(k: Keypoint, cfg: ClassifierConfig) -> bool:
    return k.score >= cfg.min_kp_score


def classify(
    poses: list[Pose], stats: FrameStats, cfg: ClassifierConfig | None = None
) -> Observation:
    cfg = cfg or ClassifierConfig()

    if stats.mean < cfg.min_mean_brightness:
        return Observation(Presence.UNKNOWN, 0.0, f"too dark (mean {stats.mean:.0f})")
    if stats.std < cfg.min_brightness_std:
        return Observation(Presence.UNKNOWN, 0.0, f"lens covered? (std {stats.std:.1f})")

    people = [p for p in poses if p.score >= cfg.min_pose_score]
    if not people:
        # Bright, textured image with nobody in it: confident AWAY.
        return Observation(Presence.AWAY, 0.9, "no person detected")
    if len(people) > 1:
        return Observation(Presence.UNKNOWN, 0.0, f"{len(people)} people in frame")

    return _classify_person(people[0], cfg)


def _classify_person(pose: Pose, cfg: ClassifierConfig) -> Observation:
    ls, rs = pose.kp(KP.LEFT_SHOULDER), pose.kp(KP.RIGHT_SHOULDER)
    head = [pose.kp(i) for i in (KP.NOSE, KP.LEFT_EYE, KP.RIGHT_EYE)]

    if not (_visible(ls, cfg) and _visible(rs, cfg)):
        # A body without shoulders in view: standing with head/shoulders above the frame
        # is the common case, but a hips-only view is too ambiguous to call reliably.
        if _thigh_vertical(pose, cfg) and not any(_visible(k, cfg) for k in head):
            return Observation(Presence.STANDING, 0.6, "shoulders out of frame, thighs vertical")
        return Observation(Presence.UNKNOWN, 0.0, "shoulders not visible")

    shoulder_y = (ls.y + rs.y) / 2
    width = max(abs(ls.x - rs.x), 0.05)  # guard against side-on poses
    rise = (cfg.seated_shoulder_y - shoulder_y) / width
    conf = min(ls.score, rs.score, pose.score)

    if _thigh_vertical(pose, cfg):
        return Observation(Presence.STANDING, conf, f"thighs vertical (rise {rise:.2f})")
    if rise >= cfg.standing_rise:
        # Confidence grows with the margin past the threshold.
        margin = min((rise - cfg.standing_rise) / cfg.standing_rise, 1.0)
        return Observation(Presence.STANDING, conf * (0.6 + 0.4 * margin), f"rise {rise:.2f}")
    # Near the threshold the call is uncertain: scale confidence down.
    margin = min((cfg.standing_rise - rise) / cfg.standing_rise, 1.0)
    return Observation(Presence.SITTING, conf * (0.5 + 0.5 * margin), f"rise {rise:.2f}")


def _thigh_vertical(pose: Pose, cfg: ClassifierConfig) -> bool:
    """Hip above knee by more than the hip-knee horizontal offset, on either side."""
    for hip, knee in ((KP.LEFT_HIP, KP.LEFT_KNEE), (KP.RIGHT_HIP, KP.RIGHT_KNEE)):
        h, k = pose.kp(hip), pose.kp(knee)
        if _visible(h, cfg) and _visible(k, cfg):
            dy, dx = k.y - h.y, abs(k.x - h.x)
            if dy > 0.1 and dy > 2 * dx:
                return True
    return False
