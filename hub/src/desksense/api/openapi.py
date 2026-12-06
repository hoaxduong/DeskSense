"""Print the OpenAPI schema for web/lib/api-types.ts: `python -m desksense.api.openapi`."""

from __future__ import annotations

import json

from desksense.api.app import create_app
from desksense.config import Settings

if __name__ == "__main__":
    app = create_app(Settings(mqtt_enabled=False, web_dir=None, db_path=None))
    print(json.dumps(app.openapi(), indent=2, ensure_ascii=False))
