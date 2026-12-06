"""Vision status, controls and the debug view for the dashboard.

Pixels never leave the Pi (ADR 0002). The debug view exposes keypoints (numbers) only while
debug mode is on: switched on by hand from the dashboard and off again after a few minutes.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from desksense.domain.models import Presence
from desksense.vision.detector import CalibrationError
from desksense.vision.runtime import Vision, cpu_temp_c


class KeypointOut(BaseModel):
    x: float
    y: float
    score: float


class ObservationOut(BaseModel):
    presence: Presence
    confidence: float
    reason: str


class VisionDebugOut(BaseModel):
    """Only present while debug mode is on."""

    keypoints: list[KeypointOut] | None  # COCO-17 order, frame-normalised; None = no pose
    pose_score: float | None


class VisionOut(BaseModel):
    enabled: bool
    status: str  # disabled | starting | running | paused | error | stopped
    error: str | None
    paused: bool
    fps_target: float | None
    fps_actual: float | None
    capture_ms: float | None
    inference_ms: float | None
    cpu_temp_c: float | None
    updated_at: datetime | None
    brightness_mean: float | None
    brightness_std: float | None
    observation: ObservationOut | None  # latest single frame, before filtering
    filtered: Presence | None  # debounced state sent to the hub
    candidate: Presence | None  # state the filter is waiting to confirm
    candidate_since: datetime | None
    seated_shoulder_y: float | None
    standing_rise: float | None
    min_confidence: float | None
    debug_until: datetime | None
    debug: VisionDebugOut | None


class VisionControlIn(BaseModel):
    paused: bool | None = None
    debug: bool | None = None


class CalibrateOut(BaseModel):
    seated_shoulder_y: float


def vision_out(vision: Vision, now: datetime) -> VisionOut:
    det = vision.detector
    if det is None:
        return VisionOut(
            enabled=False,
            status="disabled" if vision.setup_error is None else "error",
            error=vision.setup_error,
            paused=False,
            fps_target=None,
            fps_actual=None,
            capture_ms=None,
            inference_ms=None,
            cpu_temp_c=cpu_temp_c(),
            updated_at=None,
            brightness_mean=None,
            brightness_std=None,
            observation=None,
            filtered=None,
            candidate=None,
            candidate_since=None,
            seated_shoulder_y=None,
            standing_rise=None,
            min_confidence=None,
            debug_until=None,
            debug=None,
        )
    last, obs = det.last, det.last_observation
    debug = None
    if vision.debug_active(now):
        pose = last.poses[0] if last and last.poses else None
        debug = VisionDebugOut(
            keypoints=[KeypointOut(x=k.x, y=k.y, score=k.score) for k in pose.keypoints]
            if pose
            else None,
            pose_score=pose.score if pose else None,
        )
    return VisionOut(
        enabled=True,
        status=det.status,
        error=det.error,
        paused=det.paused,
        fps_target=det.fps,
        fps_actual=det.actual_fps,
        capture_ms=last.capture_ms if last else None,
        inference_ms=last.inference_ms if last else None,
        cpu_temp_c=cpu_temp_c(),
        updated_at=last.at if last else None,
        brightness_mean=last.stats.mean if last and last.stats else None,
        brightness_std=last.stats.std if last and last.stats else None,
        observation=ObservationOut(
            presence=obs.presence, confidence=obs.confidence, reason=obs.reason
        )
        if obs
        else None,
        filtered=det.filter.state,
        candidate=det.filter.candidate,
        candidate_since=det.filter.candidate_since,
        seated_shoulder_y=det.classifier.seated_shoulder_y,
        standing_rise=det.classifier.standing_rise,
        min_confidence=det.filter.cfg.min_confidence,
        debug_until=vision.debug_until if debug else None,
        debug=debug,
    )


def vision_router(vision: Vision) -> APIRouter:
    api = APIRouter(prefix="/vision", tags=["vision"])
    clock = vision.hub.clock
    disabled: dict[int | str, dict[str, Any]] = {409: {"description": "Vision is disabled"}}

    def detector_or_409() -> None:
        if vision.detector is None:
            raise HTTPException(409, "Vision is disabled on this hub")

    @api.get("")
    def get_vision() -> VisionOut:
        return vision_out(vision, clock())

    @api.patch("", responses=disabled)
    def patch_vision(body: VisionControlIn) -> VisionOut:
        """Pause/resume the camera, switch the debug view on/off."""
        detector_or_409()
        assert vision.detector is not None
        now = clock()
        if body.paused is not None:
            vision.detector.set_paused(body.paused)
            vision.save()
            if body.paused:
                vision.set_debug(False, now)
        if body.debug is not None:
            vision.set_debug(body.debug, now)
        return vision_out(vision, now)

    @api.get(
        "/frame.jpg",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}}}, 404: {"description": "No preview"}},
    )
    def frame() -> Response:
        """Latest camera frame, only while debug mode is on. Served from RAM, never cached."""
        jpeg = vision.preview(clock())
        if not jpeg:
            raise HTTPException(404, "No preview (debug mode off, paused, or no frame yet)")
        return Response(
            jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store, max-age=0", "Pragma": "no-cache"},
        )

    @api.post("/calibrate", responses={**disabled, 422: {"description": "No usable pose"}})
    def calibrate() -> CalibrateOut:
        """Take the current shoulder height as the seated baseline (sit normally first)."""
        detector_or_409()
        assert vision.detector is not None
        try:
            y = vision.detector.calibrate_seated()
        except CalibrationError as exc:
            raise HTTPException(422, str(exc)) from exc
        vision.save()
        return CalibrateOut(seated_shoulder_y=y)

    return api
