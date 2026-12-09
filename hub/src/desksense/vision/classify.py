"""Single-frame classification: poses + frame stats -> Observation (label, confidence, why).

Geometry assumes a desk webcam looking at the upper body. The main signal is how high the
shoulders sit in the frame compared with a calibrated seated baseline: standing up lifts them
by roughly a torso length (often out of the top of the frame). A visible, extended leg can
identify standing when the head and shoulders are cropped out.

The thresholds are provisional: tune them on the (local, uncommitted) evaluation dataset.
The rule from ADR 0002 / the engine still holds: when in doubt, say UNKNOWN.
"""

from __future__ import annotations

import math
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
    # Shoulder width measured at calibration. With the camera at an angle the shoulders look
    # narrower and change with every twist of the body, so a fixed seated reference is steadier.
    seated_scale: float | None = None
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
    shoulders = [k for k in (ls, rs) if _visible(k, cfg)]

    if not shoulders:
        if not any(_visible(k, cfg) for k in head) and _extended_leg_visible(pose, cfg):
            return Observation(Presence.STANDING, 0.6, "shoulders out of frame, leg extended")
        return Observation(Presence.UNKNOWN, 0.0, "shoulders not visible")

    width = cfg.seated_scale or _scale(pose, cfg)
    if width is None:
        return Observation(Presence.UNKNOWN, 0.0, "one shoulder, no scale reference")
    shoulder_y = sum(k.y for k in shoulders) / len(shoulders)
    rise = (cfg.seated_shoulder_y - shoulder_y) / width
    conf = min(*(k.score for k in shoulders), pose.score)
    if len(shoulders) == 1:
        conf *= 0.8  # one shoulder: a little less sure
    tag = "" if len(shoulders) == 2 else ", one shoulder"

    # A seated thigh can look vertical when it points towards a frontal camera.
    # Preserve the calibrated shoulder estimate when the upper body is visible.
    if rise >= cfg.standing_rise:
        # Confidence grows with the margin past the threshold.
        margin = min((rise - cfg.standing_rise) / cfg.standing_rise, 1.0)
        return Observation(Presence.STANDING, conf * (0.6 + 0.4 * margin), f"rise {rise:.2f}{tag}")
    # Near the threshold the call is uncertain: scale confidence down.
    margin = min((cfg.standing_rise - rise) / cfg.standing_rise, 1.0)
    return Observation(Presence.SITTING, conf * (0.5 + 0.5 * margin), f"rise {rise:.2f}{tag}")


def _scale(pose: Pose, cfg: ClassifierConfig) -> float | None:
    """Shoulder width; with one shoulder hidden, estimated from the eyes (~1/3 of it)."""
    ls, rs = pose.kp(KP.LEFT_SHOULDER), pose.kp(KP.RIGHT_SHOULDER)
    if _visible(ls, cfg) and _visible(rs, cfg):
        return max(math.dist((ls.x, ls.y), (rs.x, rs.y)), 0.05)  # guard against side-on poses
    le, re = pose.kp(KP.LEFT_EYE), pose.kp(KP.RIGHT_EYE)
    if _visible(le, cfg) and _visible(re, cfg):
        return max(3 * math.dist((le.x, le.y), (re.x, re.y)), 0.05)
    return None


def _extended_leg_visible(pose: Pose, cfg: ClassifierConfig) -> bool:
    """Require a visible hip, knee and ankle aligned downwards on the same leg."""
    legs = (
        (KP.LEFT_HIP, KP.LEFT_KNEE, KP.LEFT_ANKLE),
        (KP.RIGHT_HIP, KP.RIGHT_KNEE, KP.RIGHT_ANKLE),
    )
    for leg in legs:
        points = [pose.kp(joint) for joint in leg]
        if not all(_visible(p, cfg) and 0 <= p.x <= 1 and 0 <= p.y <= 1 for p in points):
            continue
        hip, knee, ankle = points
        thigh_drop = knee.y - hip.y
        shin_drop = ankle.y - knee.y
        if thigh_drop > max(0.1, 2 * abs(knee.x - hip.x)) and shin_drop > max(
            0.05, 2 * abs(ankle.x - knee.x)
        ):
            return True
    return False
