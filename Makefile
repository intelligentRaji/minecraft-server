.DEFAULT_GOAL := help
.PHONY: help lint test client-build client-e2e local-up local-down local-restart local-logs local-status

MC_DEV_DIR ?= deploy/dev
MC_PROD_DIR ?= deploy/prod
MC_WG_DIR ?= deploy/wireguard
LOCAL_ENV_FILE ?= $(if $(wildcard $(MC_DEV_DIR)/.env),$(MC_DEV_DIR)/.env,$(if $(wildcard .env),.env,.env.example))
LOCAL_COMPOSE := docker compose -f docker-compose.yml -f docker-compose.local.yml --env-file $(LOCAL_ENV_FILE)

help: ## Show root targets and environment Makefile shortcuts
	@echo "Usage: make <target>"
	@echo ""
	@echo "Repository Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'
	@echo ""
	@echo "Environment Shortcuts (forward to MC_*_DIR / deploy/<env>/Makefile):"
	@echo "  dev-<target>             Run a dev target (e.g. make dev-up, make dev-restart, make dev-help)"
	@echo "  prod-<target>            Run a prod target (e.g. make prod-up, make prod-update, make prod-help)"
	@echo "  wg-<target>              Run a WireGuard target (e.g. make wg-up, make wg-status, make wg-help)"

dev-%:
	@$(MAKE) --no-print-directory REPO_ROOT="$(CURDIR)" -C "$(MC_DEV_DIR)" $*

prod-%:
	@$(MAKE) --no-print-directory REPO_ROOT="$(CURDIR)" DEV_DIR="$(abspath $(MC_DEV_DIR))" -C "$(MC_PROD_DIR)" $*

wg-%:
	@$(MAKE) --no-print-directory -C "$(MC_WG_DIR)" $*

local-up: ## Build and start local stack from docker-compose.yml + docker-compose.local.yml
	$(LOCAL_COMPOSE) up -d --build

local-down: ## Stop local stack
	$(LOCAL_COMPOSE) down

local-restart: ## Restart local mc container (ensuring modsync-api is healthy first)
	$(LOCAL_COMPOSE) up -d --wait modsync-api
	$(LOCAL_COMPOSE) restart mc

local-logs: ## Follow local mc container logs
	$(LOCAL_COMPOSE) logs -f mc

local-status: ## Show local stack status
	$(LOCAL_COMPOSE) ps

lint: ## Run Ruff and Pyright checks across the repository
	uv run ruff check .
	uv run pyright

test: ## Run server, bridge, per-mod, CI, modsync-api, and client unit tests
	python3 -m unittest discover -s server/sync_mods/tests -p "test_*.py" -v
	python3 -m unittest discover -s server/sync_mod_configurations/tests -p "test_*.py" -v
	python3 -m unittest discover -s server/mods/_bridge/tests -p "test_*.py" -v
	python3 -m unittest server/mods/*/test_sync.py
	python3 -m unittest discover -s ci/tests -p "test_*.py" -v
	uv --directory modsync_api run pytest -v
	uv --directory client run pytest -v

client-build: ## Build standalone client binary via PyInstaller (host OS)
	cd client && uv sync --group dev && uv run pyinstaller modsync.spec --clean --noconfirm

client-e2e: ## Run cross-platform client E2E tests against built binary
	@if [ ! -d modsync_api/.venv ]; then uv --directory modsync_api sync; fi
	uv --directory client-e2e run pytest -v
