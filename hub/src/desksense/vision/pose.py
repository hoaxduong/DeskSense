"""Vision contracts: frames in, poses out. Pure stdlib; real adapters live behind these Protocols.

Keypoints use the COCO-17 layout (MoveNet, YOLO-pose and most estimators emit it; MediaPipe's
33 points map onto it). Coordinates are normalised to the frame: x, y in [0, 1], y grows downward.

Privacy (ADR 0002): a `Frame` only ever lives in RAM. Nothing in this package writes pixels to
disk or the network; only `FrameStats` and `Pose` (numbers, no image) leave the capture step.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum
from typing import Any, Protocol


class KP(IntEnum):
    """COCO-17 keypoint indices."""

    NOSE = 0
    LEFT_EYE = 1
    RIGHT_EYE = 2
    LEFT_EAR = 3
    RIGHT_EAR = 4
    LEFT_SHOULDER = 5
    RIGHT_SHOULDER = 6
    LEFT_ELBOW = 7
    RIGHT_ELBOW = 8
    LEFT_WRIST = 9
    RIGHT_WRIST = 10
    LEFT_HIP = 11
    RIGHT_HIP = 12
    LEFT_KNEE = 13
    RIGHT_KNEE = 14
    LEFT_ANKLE = 15
    RIGHT_ANKLE = 16


@dataclass(frozen=True, slots=True)
class Keypoint:
    x: float
    y: float
    score: float  # 0..1 visibility/confidence from the estimator


@dataclass(frozen=True, slots=True)
class Pose:
    keypoints: tuple[Keypoint, ...]  # 17 entries, indexed by KP
    score: float  # whole-person confidence

    def __post_init__(self) -> None:
        if len(self.keypoints) != len(KP):
            raise ValueError(f"expected {len(KP)} keypoints, got {len(self.keypoints)}")

    def kp(self, i: KP) -> Keypoint:
        return self.keypoints[i]


@dataclass(frozen=True, slots=True)
class FrameStats:
    """Cheap image statistics (grayscale 0..255) used to detect darkness / a covered lens."""

    mean: float
    std: float


@dataclass(frozen=True, slots=True)
class Frame:
    """One captured frame. `pixels` is adapter-specific (e.g. a numpy array) and RAM-only."""

    captured_at: datetime
    pixels: Any
    stats: FrameStats


class FrameSource(Protocol):
    """Camera adapter (OpenCV/V4L2 on the Pi). `read()` returns None when no frame is available."""

    def open(self) -> None: ...
    def read(self) -> Frame | None: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class Detection:
    label: str  # COCO label, e.g. "cup"
    score: float
    box: tuple[float, float, float, float]  # x0, y0, x1, y1, frame-normalised


class ObjectDetector(Protocol):
    """Finds objects (e.g. cups) in a frame."""

    def detect(self, frame: Frame) -> list[Detection]: ...


class PoseEstimator(Protocol):
    """Model adapter (MediaPipe / MoveNet / YOLO-pose: chosen by ADR after benchmarking)."""

    def estimate(self, frame: Frame) -> list[Pose]: ...
