"""Entry point: `python -m desksense`.

Wiring (TODO, see README checklist):
    camera -> vision.PresenceDetector -> presence state machine --+
    MQTT telemetry (ESP32) -> sensors.EnvAggregator --------------+-> engine.evaluate
    engine.evaluate -> arbiter -> notifier (SSE -> web dashboard)
    dashboard POST /api/reminders/{id}/response -> UserResponse -> storage + arbiter
"""

from __future__ import annotations

import logging

from desksense import __version__

log = logging.getLogger("desksense")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log.info("DeskSense hub v%s starting (skeleton, nothing wired yet)", __version__)


if __name__ == "__main__":
    main()
