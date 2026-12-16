COMPOSE     := docker compose -f infra/docker-compose.yaml
COMPOSE_DEV := docker compose -f infra/docker-compose.yaml \
                              -f infra/docker-compose.dev.yaml
PYTHON      ?= .venv/bin/python
PIP         ?= .venv/bin/pip

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
	  awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-26s\033[0m %s\n", $$1, $$2}' | sort

# ── Local development ─────────────────────────────────────────────────────────

.PHONY: venv
venv: ## Create local virtualenv and install dev extras
	python3 -m venv .venv
	$(PIP) install -e ".[dev]"

.PHONY: demo
demo: ## Record the offline demo agent (no API keys needed)
	$(PYTHON) -m agentrewind.cli demo

QWEN_MODEL ?= qwen2.5:1.5b-instruct
.PHONY: qwen-smoke
qwen-smoke: ## Record with local Ollama, then verify replay, drift and test export in a temporary store
	$(PYTHON) scripts/qwen-smoke.py --model "$(QWEN_MODEL)"

.PHONY: ui
ui: ## Launch the local trace viewer
	$(PYTHON) -m agentrewind.cli ui

# ── Quality gates ─────────────────────────────────────────────────────────────

.PHONY: test
test: ## Run all tests
	$(PYTHON) -m pytest tests/

.PHONY: test-unit
test-unit: ## Run tests/unit/ only
	$(PYTHON) -m pytest tests/unit/

.PHONY: test-integration
test-integration: ## Run tests/integration/ only
	$(PYTHON) -m pytest tests/integration/

.PHONY: test-eval
test-eval: ## Run tests/eval/ (replay determinism)
	$(PYTHON) -m pytest tests/eval/

.PHONY: lint
lint: ## ruff check
	$(PYTHON) -m ruff check packages/ apps/ tests/ examples/ scripts/

.PHONY: format
format: ## ruff format
	$(PYTHON) -m ruff format packages/ apps/ tests/ examples/ scripts/

.PHONY: typecheck
typecheck: ## mypy
	$(PYTHON) -m mypy packages/agentrewind

.PHONY: clean
clean: ## Remove __pycache__, *.pyc, build artifacts
	find packages apps tests examples scripts -type d -name __pycache__ -prune -exec rm -rf {} +
	find packages apps tests examples scripts -type f -name '*.pyc' -delete
	rm -rf build/ dist/ *.egg-info packages/*.egg-info

# ── Docker (viewer service) ───────────────────────────────────────────────────

.PHONY: up
up: ## Start the viewer service (prod image)
	$(COMPOSE) up -d --wait

.PHONY: up-build
up-build: ## Rebuild then start
	$(COMPOSE) up -d --build --wait

.PHONY: down
down: ## Stop all services
	$(COMPOSE) down

.PHONY: build
build: ## Build all Docker images
	$(COMPOSE) build

.PHONY: logs
logs: ## Tail all service logs
	$(COMPOSE) logs -f

.PHONY: logs-api
logs-api: ## Tail API logs
	$(COMPOSE) logs -f api

.PHONY: smoke dev dev-build dev-down dev-logs shell-api down-v format-check
smoke: ## Check the running Docker viewer and replay a synthetic run outside the mounted store
	$(COMPOSE) exec -T api python -c "from urllib.request import urlopen; print(urlopen('http://127.0.0.1:7311/health', timeout=5).read().decode())"
	$(COMPOSE) exec -T api sh -ec 'export AGENTREWIND_HOME=$$(mktemp -d); agentrewind demo; agentrewind demo --replay latest'
dev: ## Start the viewer with source mounts and reload
	$(COMPOSE_DEV) up
dev-build: ## Rebuild the development viewer
	$(COMPOSE_DEV) up --build
dev-down: ## Stop the development viewer
	$(COMPOSE_DEV) down
dev-logs: ## Follow development viewer logs
	$(COMPOSE_DEV) logs -f
shell-api: ## Open a shell inside the viewer
	$(COMPOSE) exec api sh
down-v: ## Stop containers and remove Docker volumes, keeping host cassettes
	$(COMPOSE) down -v
format-check: ## Verify formatting without modifying sources
	$(PYTHON) -m ruff format --check packages/ apps/ tests/ examples/ scripts/
