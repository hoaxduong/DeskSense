"""Webcam adapter (OpenCV over V4L2). Needs the `vision` extra. Frames stay in RAM (ADR 0002)."""

from __future__ import annotations

import sys
from datetime import UTC, datetime

import cv2

from desksense.vision.pose import Frame, FrameStats


class CameraError(RuntimeError):
    pass


class OpenCVSource:
    def __init__(self, device: int | str = 0, width: int = 640, height: int = 480) -> None:
        self.device = device
        self.width, self.height = width, height
        self._cap: cv2.VideoCapture | None = None

    def open(self) -> None:
        backend = cv2.CAP_V4L2 if sys.platform.startswith("linux") else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.device, backend)
        if not cap.isOpened():
            raise CameraError(f"cannot open camera {self.device!r}")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_FPS, 5)  # we sample ~1 fps; keep USB/CPU load low
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self._cap = cap

    def read(self) -> Frame | None:
        cap = self._cap
        if cap is None:
            return None
        cap.grab()  # drop a frame the driver may have buffered since the last sample
        ok, pixels = cap.read()
        if not ok or pixels is None:
            return None
        gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
        mean, std = cv2.meanStdDev(gray)
        stats = FrameStats(mean=float(mean[0][0]), std=float(std[0][0]))
        return Frame(datetime.now(UTC), pixels, stats)

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None


def encode_jpeg(frame: Frame, quality: int = 70) -> bytes:
    """In-memory JPEG for the live debug preview. Never written to disk (ADR 0002 amended)."""
    ok, buf = cv2.imencode(".jpg", frame.pixels, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes() if ok else b""
