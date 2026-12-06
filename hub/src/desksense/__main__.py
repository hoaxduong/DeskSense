"""Entry point: `python -m desksense` (or the `desksense-hub` script).

Wiring:
    ESP32 --MQTT--> sensors.MqttIngest -> Hub (EnvAggregator)        --+
    presence (manual via API now; vision.PresenceDetector later) -> Hub --+-> rules -> Arbiter
    Hub --SSE--> web dashboard;  dashboard --POST response--> Hub -> Arbiter
"""

from __future__ import annotations

import logging

import uvicorn

from desksense import __version__
from desksense.api.app import create_app
from desksense.config import Settings

log = logging.getLogger("desksense")


def main() -> None:
    settings = Settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    log.info(
        "DeskSense hub v%s starting on %s:%s", __version__, settings.http_host, settings.http_port
    )
    uvicorn.run(
        create_app(settings),
        host=settings.http_host,
        port=settings.http_port,
        log_level=settings.log_level.lower(),
        access_log=False,
        # Open SSE streams never end on their own: don't let them block a restart
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    main()
