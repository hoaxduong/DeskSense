"""Typed configuration from environment (prefix DESKSENSE_) and optional .env file."""

from __future__ import annotations

from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DESKSENSE_", env_file=".env", extra="ignore")

    device_id: str = "desk-01"

    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    mqtt_enabled: bool = True

    http_host: str = "0.0.0.0"  # firewall (ufw) restricts access to the LAN
    http_port: int = 8000
    web_dir: Path | None = None  # built dashboard (web/dist/client); None = API only

    # SQLite database (WAL). None = in-memory only (tests, OpenAPI dump).
    # On the Pi: /var/lib/desksense/desksense.db (systemd StateDirectory).
    db_path: Path | None = Path("var/desksense.db")
    telemetry_retention_days: int = 30
    reminder_retention_days: int = 365
    # After a restart shorter than this (deploy, crash), presence is restored instead of UNKNOWN.
    presence_restore_seconds: int = 300

    # On-device vision (ADR 0002, 0008). Needs `uv sync --extra vision` and the model file.
    vision_enabled: bool = False
    vision_device: str = "/dev/video0"  # or a camera index such as "0"
    vision_fps: float = 1.0
    vision_width: int = 640
    vision_height: int = 480
    vision_model_path: Path = Path("models/movenet_singlepose_lightning_int8.tflite")
    vision_threads: int = 2
    # The debug view (keypoints on the dashboard) switches itself off after this long.
    vision_debug_minutes: int = 10

    tick_seconds: float = 10.0
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"
