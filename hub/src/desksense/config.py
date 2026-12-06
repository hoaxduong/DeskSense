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

    tick_seconds: float = 10.0
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"
