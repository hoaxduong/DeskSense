from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from desksense.api.app import create_app
from desksense.config import Settings
from desksense.domain.models import Presence
from desksense.service import Hub
from desksense.vision.detector import PresenceDetector
from tests.test_vision import FakeEstimator, FakeSource


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 6, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def settings() -> Settings:
    return Settings(mqtt_enabled=False, web_dir=None, tick_seconds=3600, db_path=None)


def test_vision_disabled_by_default() -> None:
    with TestClient(create_app(settings(), Hub())) as client:
        body = client.get("/api/vision").json()
        assert body["enabled"] is False
        assert body["status"] == "disabled"
        assert client.patch("/api/vision", json={"paused": True}).status_code == 409
        assert client.post("/api/vision/calibrate").status_code == 409


def test_missing_model_reports_error_instead_of_crashing() -> None:
    s = settings()
    s.vision_enabled = True
    s.vision_model_path = s.vision_model_path.with_name("missing.tflite")
    with TestClient(create_app(s, Hub())) as client:
        body = client.get("/api/vision").json()
        assert body["enabled"] is False
        assert body["status"] == "error"
        assert "make vision-model" in body["error"]


def test_status_debug_view_pause_and_calibrate() -> None:
    clock = Clock()
    hub = Hub(clock=clock)
    det = PresenceDetector(
        FakeSource(),
        FakeEstimator(),
        lambda p: hub.set_presence(p, "vision"),
        clock=clock,
    )
    with TestClient(create_app(settings(), hub, det)) as client:
        for _ in range(12):
            clock.now += timedelta(seconds=1)
            det.step()
        assert hub.presence is Presence.SITTING
        assert hub.presence_source == "vision"

        body = client.get("/api/vision").json()
        assert body["enabled"]
        assert body["filtered"] == "sitting"
        assert body["observation"]["presence"] == "sitting"
        assert body["brightness_mean"] == 120
        assert body["debug"] is None  # keypoints only in debug mode

        body = client.patch("/api/vision", json={"debug": True}).json()
        assert len(body["debug"]["keypoints"]) == 17
        clock.now += timedelta(minutes=11)
        assert client.get("/api/vision").json()["debug"] is None  # expired by itself

        assert client.post("/api/vision/calibrate").json() == {
            "seated_shoulder_y": 0.55,
            "seated_scale": 0.2,
        }

        body = client.patch("/api/vision", json={"paused": True}).json()
        assert body["paused"] is True
        assert hub.presence is Presence.UNKNOWN


def test_live_preview_only_in_debug_mode_and_never_cached() -> None:
    clock = Clock()
    hub = Hub(clock=clock)
    det = PresenceDetector(
        FakeSource(), FakeEstimator(), lambda p: None, clock=clock, encoder=lambda f: b"JPEG"
    )
    with TestClient(create_app(settings(), hub, det)) as client:
        det.step()
        assert det.preview is None  # not encoded unless debug is on
        assert client.get("/api/vision/frame.jpg").status_code == 404

        client.patch("/api/vision", json={"debug": True})
        det.step()
        r = client.get("/api/vision/frame.jpg")
        assert r.status_code == 200
        assert r.content == b"JPEG"
        assert r.headers["content-type"] == "image/jpeg"
        assert "no-store" in r.headers["cache-control"]

        clock.now += timedelta(minutes=11)  # debug expires by itself
        assert client.get("/api/vision/frame.jpg").status_code == 404
        assert det.preview is None  # dropped from RAM

        client.patch("/api/vision", json={"debug": True})
        det.step()
        client.patch("/api/vision", json={"debug": False})
        assert det.preview is None
