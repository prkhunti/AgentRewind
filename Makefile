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
	python3.12 -m venv .venv
	$(PIP) install -e ".[dev]"

.PHONY: demo
demo: ## Record the offline demo agent (no API keys needed)
	$(PYTHON) -m agentrewind.cli demo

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
	$(PYTHON) -m ruff check packages/ apps/ tests/ examples/

.PHONY: format
format: ## ruff format
	$(PYTHON) -m ruff format packages/ apps/ tests/ examples/

.PHONY: typecheck
typecheck: ## mypy
	$(PYTHON) -m mypy packages/agentrewind

.PHONY: clean
clean: ## Remove __pycache__, *.pyc, build artifacts
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type f -name '*.pyc' -delete
	rm -rf build/ dist/ *.egg-info packages/*.egg-info

# ── Docker (viewer service) ───────────────────────────────────────────────────

.PHONY: up
up: ## Start the viewer service (prod image)
	$(COMPOSE) up -d

.PHONY: up-build
up-build: ## Rebuild then start
	$(COMPOSE) up -d --build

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
