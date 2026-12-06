.PHONY: help hub-sync hub-lint hub-test hub-run fw-build fw-upload fw-monitor broker-up broker-down \
	web-install web-dev web-build api-types deploy-pi

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

hub-sync: ## Install hub dependencies (dev)
	cd hub && uv sync

hub-lint: ## Lint + format check + type check hub
	cd hub && uv run ruff check . && uv run ruff format --check . && uv run mypy src

hub-test: ## Run hub unit tests
	cd hub && uv run pytest

hub-run: ## Run hub service locally
	cd hub && uv run python -m desksense

PNPM ?= pnpm
PI ?= pi@192.168.50.158

web-install: ## Install web dependencies
	cd web && $(PNPM) install --frozen-lockfile

web-dev: ## Dashboard dev server (HUB_URL=http://desksense.local:8000 to use the Pi)
	cd web && $(PNPM) dev

web-build: ## Build dashboard (static export -> web/dist/client)
	cd web && $(PNPM) build

api-types: ## Regenerate web/lib/api-types.ts from the hub OpenAPI schema
	cd hub && uv run python -m desksense.api.openapi > ../web/lib/openapi.json
	# openapi-typescript 7 needs the TypeScript 5 JS API (the project uses TS 7 native)
	cd web && npx -y -p typescript@5 -p openapi-typescript@7 openapi-typescript lib/openapi.json -o lib/api-types.ts

deploy-pi: web-build ## Rsync hub + dashboard to the Pi, sync deps, restart service
	rsync -az --delete --exclude .venv --exclude '__pycache__' --exclude '.*_cache' --exclude .coverage hub deploy $(PI):/opt/desksense/
	rsync -az --delete web/dist/client/ $(PI):/opt/desksense/web/
	ssh $(PI) 'cd /opt/desksense/hub && ~/.local/bin/uv sync --locked --no-dev --python /usr/bin/python3 -q && sudo systemctl restart desksense-hub'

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
