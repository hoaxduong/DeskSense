.PHONY: help hub-sync hub-lint hub-test hub-run fw-build fw-upload fw-monitor broker-up broker-down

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
