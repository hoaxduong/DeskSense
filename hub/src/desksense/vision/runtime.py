"""Vision wiring for the hub: build the detector from settings, persist its settings, and the
manually-enabled, self-expiring debug mode (ADR 0002: debug only on request, with a warning)."""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from desksense.domain.models import Presence
from desksense.vision.actions import ActionEvent
from desksense.vision.detector import PresenceDetector

if TYPE_CHECKING:
    from desksense.config import Settings
    from desksense.service import Hub

log = logging.getLogger(__name__)

STATE_KEY = "vision"
THERMAL = Path("/sys/class/thermal/thermal_zone0/temp")


def build_detector(
    settings: Settings,
    on_change: Callable[[Presence], None],
    on_action: Callable[[ActionEvent], None] | None = None,
) -> PresenceDetector:
    """Real camera + MoveNet (+ EfficientDet for cups). Heavy deps imported only when enabled."""
    from desksense.vision.hands import PalmDetector  # noqa: PLC0415
    from desksense.vision.movenet import MoveNetEstimator  # noqa: PLC0415
    from desksense.vision.objects import EfficientDetDetector  # noqa: PLC0415
    from desksense.vision.opencv_source import OpenCVSource, encode_jpeg  # noqa: PLC0415

    if not settings.vision_model_path.is_file():
        raise FileNotFoundError(
            f"vision model not found at {settings.vision_model_path} (run `make vision-model`)"
        )
    objects = None
    if settings.vision_objects_model_path.is_file():
        objects = EfficientDetDetector(settings.vision_objects_model_path, settings.vision_threads)
    else:
        log.warning(
            "No object model at %s: drinking is pose-only and will not be counted",
            settings.vision_objects_model_path,
        )
    hands = None
    if settings.vision_hands_model_path.is_file():
        hands = PalmDetector(settings.vision_hands_model_path, settings.vision_threads)
    else:
        log.warning(
            "No hand model at %s: drinking needs a visible cup", settings.vision_hands_model_path
        )
    device: int | str = (
        int(settings.vision_device) if settings.vision_device.isdigit() else settings.vision_device
    )
    return PresenceDetector(
        OpenCVSource(device, settings.vision_width, settings.vision_height),
        MoveNetEstimator(settings.vision_model_path, settings.vision_threads),
        on_change,
        fps=settings.vision_fps,
        encoder=encode_jpeg,
        on_action=on_action,
        objects=objects,
        hands=hands,
        burst_fps=settings.vision_burst_fps,
    )


class Vision:
    """What the API talks to. `detector` is None when vision is disabled."""

    def __init__(
        self, hub: Hub, detector: PresenceDetector | None, debug_for: timedelta, error: str | None
    ) -> None:
        self.hub = hub
        self.detector = detector
        self.debug_for = debug_for
        self.debug_until: datetime | None = None
        self.setup_error = error

    def debug_active(self, now: datetime) -> bool:
        return self.debug_until is not None and now < self.debug_until

    def set_debug(self, on: bool, now: datetime) -> None:
        self.debug_until = now + self.debug_for if on else None
        if self.detector is not None:
            if self.debug_until is not None:
                self.detector.start_preview(self.debug_until)
            else:
                self.detector.stop_preview()
        log.warning("Vision debug view %s", "ON (live image on LAN, RAM only)" if on else "off")

    def preview(self, now: datetime) -> bytes | None:
        if self.detector is None or not self.debug_active(now):
            if self.detector is not None:
                self.detector.stop_preview()  # expired: drop the last frame from RAM
            return None
        return self.detector.preview

    def restore(self) -> None:
        if self.detector is None or self.hub.store is None:
            return
        saved: dict[str, Any] = self.hub.store.get_state(STATE_KEY) or {}
        det = self.detector
        if isinstance(y := saved.get("seated_shoulder_y"), float):
            det.classifier = dataclasses.replace(det.classifier, seated_shoulder_y=y)
        if isinstance(scale := saved.get("seated_scale"), float):
            det.classifier = dataclasses.replace(det.classifier, seated_scale=scale)
        det.paused = bool(saved.get("paused", False))

    def save(self) -> None:
        if self.detector is None or self.hub.store is None:
            return
        store, det = self.hub.store, self.detector
        value = {
            "seated_shoulder_y": det.classifier.seated_shoulder_y,
            "seated_scale": det.classifier.seated_scale,
            "paused": det.paused,
        }
        try:
            store.set_state(STATE_KEY, value, self.hub.clock())
        except Exception:
            log.exception("Saving vision settings failed")


def cpu_temp_c() -> float | None:
    try:
        return int(THERMAL.read_text().strip()) / 1000
    except (OSError, ValueError):
        return None
