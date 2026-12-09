.PHONY: help hub-sync hub-lint hub-test hub-run vision-model fw-build fw-upload fw-monitor broker-up broker-down \
	web-install web-dev web-build api-types deploy-pi room-assets sim-run db-upgrade db-status db-revision db-history

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

hub-sync: ## Install hub dependencies (dev, incl. vision)
	cd hub && uv sync --extra vision

# Vision models (ADR 0008, 0009). Pinned by checksum; not committed (hub/models/).
#   MoveNet SinglePose Lightning int8: pose.  EfficientDet-Lite0: cups/bottles.
#   MediaPipe palm detection lite: hands (a palm over the mouth = drinking).
POSE_MODEL := hub/models/movenet_singlepose_lightning_int8.tflite
POSE_MODEL_URL := https://tfhub.dev/google/lite-model/movenet/singlepose/lightning/tflite/int8/4?lite-format=tflite
POSE_MODEL_SHA256 := cd7cc22fa946e5d146a7b98d496853e1923e22828d3972d579973f27f91bb105
OBJECTS_MODEL := hub/models/efficientdet_lite0.tflite
OBJECTS_MODEL_URL := https://tfhub.dev/tensorflow/lite-model/efficientdet/lite0/detection/metadata/1?lite-format=tflite
OBJECTS_MODEL_SHA256 := 2e04c53bfeac0ac2a30c057c7e2a777594ce39baaac35a92f74fb1e8c4fc4e0b
HANDS_MODEL := hub/models/palm_detection_lite.tflite
HANDS_MODEL_URL := https://storage.googleapis.com/mediapipe-assets/palm_detection_lite.tflite
HANDS_MODEL_SHA256 := e9a4aaddf90dda56a87235303cf00e4c2d3fb28725f68fd88772997dac905c18

define fetch_model
	@test -f $(1) || { curl -fsSL -o $(1).part '$(2)' && mv $(1).part $(1); }
	@echo "$(3)  $(1)" | shasum -a 256 -c -
endef

vision-model: ## Download the vision models into hub/models/ (checksum verified)
	@mkdir -p hub/models
	$(call fetch_model,$(POSE_MODEL),$(POSE_MODEL_URL),$(POSE_MODEL_SHA256))
	$(call fetch_model,$(OBJECTS_MODEL),$(OBJECTS_MODEL_URL),$(OBJECTS_MODEL_SHA256))
	$(call fetch_model,$(HANDS_MODEL),$(HANDS_MODEL_URL),$(HANDS_MODEL_SHA256))

hub-lint: ## Lint + format check + type check hub
	cd hub && uv run ruff check . && uv run ruff format --check . && uv run mypy src

hub-test: ## Run hub unit tests
	cd hub && uv run pytest

hub-run: ## Run hub service locally
	cd hub && uv run python -m desksense

db-upgrade: ## Migrate the local database to head (the hub also does this on start)
	cd hub && uv run desksense-db upgrade

db-status: ## Local database revision + row counts
	cd hub && uv run desksense-db status

db-history: ## List migrations
	cd hub && uv run desksense-db history

# Next id = number of existing migrations + 1, zero-padded (v0002_xxx.py, ...).
# Autogenerate diffs schema.py against a scratch db at head, so your local data is untouched.
db-revision: ## New migration from schema.py changes: make db-revision m="add foo column"
	@test -n "$(m)" || (echo 'usage: make db-revision m="describe the change"' && exit 1)
	cd hub && tmp=$$(mktemp -d) && \
	  uv run desksense-db --db $$tmp/rev.db upgrade && \
	  uv run alembic -x db=$$tmp/rev.db revision --autogenerate \
	    --rev-id $$(printf '%04d' $$(( $$(ls src/desksense/db/migrations/versions/v*.py | wc -l) + 1 ))) \
	    -m "$(m)"; rm -rf $$tmp
	@echo "Review the new file in hub/src/desksense/db/migrations/versions/, then make hub-test"

PNPM ?= pnpm
PI ?= pi@192.168.50.158

web-install: ## Install web dependencies
	cd web && $(PNPM) install --frozen-lockfile

web-dev: ## Dashboard dev server (HUB_URL=http://desksense.local:8000 to use the Pi)
	cd web && $(PNPM) dev

web-build: ## Build dashboard (static export -> web/dist/client)
	cd web && $(PNPM) build

room-assets: ## Fetch NVIDIA SimReady models and convert them to web/public/models/*.glb
	cd tools/simready && uv run --no-project --with-requirements requirements.txt python build.py --out ../../web/public/models

sim-run: ## Run the virtual sensor (simulated room over MQTT; DESKSENSE_SIM_* settings)
	cd hub && uv run python -m desksense.sim

api-types: ## Regenerate web/lib/api-types.ts from the hub OpenAPI schema
	cd hub && uv run python -m desksense.api.openapi > ../web/lib/openapi.json
	# openapi-typescript 7 needs the TypeScript 5 JS API (the project uses TS 7 native)
	cd web && npx -y -p typescript@5 -p openapi-typescript@7 openapi-typescript lib/openapi.json -o lib/api-types.ts

deploy-pi: web-build vision-model ## Rsync hub + dashboard to the Pi, sync deps, restart service
	rsync -az --delete --exclude .venv --exclude '__pycache__' --exclude '.*_cache' --exclude .coverage --exclude var hub deploy $(PI):/opt/desksense/
	rsync -az --delete web/dist/client/ $(PI):/opt/desksense/web/
	ssh $(PI) 'cd /opt/desksense/hub && ~/.local/bin/uv sync --locked --no-dev --extra vision --python /usr/bin/python3 -q && sudo systemctl restart desksense-hub'

fw-build: ## Build ESP32 firmware
	cd firmware && pio run

fw-upload: ## Flash ESP32
	cd firmware && pio run -t upload

fw-monitor: ## Serial monitor
	cd firmware && pio device monitor

broker-up: ## Start local MQTT broker
	docker compose -f deploy/docker-compose.yml up -d

broker-down: ## Stop local MQTT broker
	docker compose -f deploy/docker-compose.yml down
