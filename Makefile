.PHONY: help up down restart reload logs modsync-logs status sync-dry invite-link \
	wg-up wg-down wg-status \
	prod-sync-dry prod-sync prod-promote-mods-dry prod-promote-mods prod-update prod-update-client \
	lint test client-build client-e2e \
	chunky-progress chunky-start chunky-pause chunky-continue chunky-cancel chunky-selection

ENV ?= dev
DEV_DIR ?= deploy/dev
PROD_DIR ?= deploy/prod
WG_COMPOSE := docker compose -f deploy/wireguard/docker-compose.yml

ifeq ($(ENV),dev)
  ENV_DIR := $(DEV_DIR)
  COMPOSE := docker compose -f deploy/dev/docker-compose.yml --env-file $(DEV_DIR)/.env
  MODSYNC_PORT := 8081
  DEFAULT_MODSYNC_URL := http://localhost:8081
else ifeq ($(ENV),prod)
  ENV_DIR := $(PROD_DIR)
  COMPOSE := docker compose -f $(PROD_DIR)/runtime/docker-compose.yml --env-file $(PROD_DIR)/.env
  MODSYNC_PORT := 8080
  DEFAULT_MODSYNC_URL := http://localhost:8080
else
  $(error Invalid ENV='$(ENV)' (expected 'dev' or 'prod'))
endif

PROD_COMPOSE := docker compose -f $(PROD_DIR)/runtime/docker-compose.yml --env-file $(PROD_DIR)/.env

define REQUIRE_WG
	@docker inspect -f '{{.State.Health.Status}}' mc-wireguard-tunnel 2>/dev/null | grep -qx healthy || { echo "ERROR: mc-wireguard-tunnel is not healthy (run 'make wg-up' first)." >&2; exit 1; }
endef

define REQUIRE_PROD_ENV
	@if [ "$(ENV)" != "prod" ]; then echo "ERROR: Chunky targets only run against ENV=prod (e.g. 'make $@ ENV=prod')." >&2; exit 1; fi
endef

help: ## Show this help message (use ENV=dev|prod for server targets, default: dev)
	@echo "Usage: make [target] [ENV=dev|prod]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

up: ## Start Minecraft server + ModSync API (ENV=dev|prod)
ifeq ($(ENV),prod)
	$(REQUIRE_WG)
endif
	$(COMPOSE) up -d --build

down: ## Stop server stack (ENV=dev|prod)
	$(COMPOSE) down

restart: ## Ensure modsync-api is running and restart Minecraft server (ENV=dev|prod)
ifeq ($(ENV),prod)
	$(REQUIRE_WG)
endif
	$(COMPOSE) up -d --wait modsync-api
	$(COMPOSE) restart mc

reload: ## Refresh modsync-api manifest (ENV=dev|prod; pushes WS update only if server-client changed)
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(ENV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(ENV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	curl -fsS -X POST -H "X-Admin-Token: $$token" http://127.0.0.1:$(MODSYNC_PORT)/api/reload && echo ""

logs: ## Follow Minecraft server logs in real-time (ENV=dev|prod)
	$(COMPOSE) logs -f mc

modsync-logs: ## Follow ModSync API logs in real-time (ENV=dev|prod)
	$(COMPOSE) logs -f modsync-api

status: ## Show container status (ENV=dev|prod)
	$(COMPOSE) ps

sync-dry: ## Preview server mod synchronization without modifying files (ENV=dev|prod)
ifeq ($(ENV),prod)
	MODPACK_DIR=$(PROD_DIR)/modpack MC_DATA_DIR=$(PROD_DIR)/data python3 server/sync_mods.py --dry-run --skip-api
else
	python3 server/sync_mods.py --dry-run --skip-api
endif

invite-link: ## Print modsync:// invite link from $(ENV_DIR)/.env (ENV=dev|prod)
	@url="$${MODSYNC_SERVER_URL:-}"; token="$${MODSYNC_CLIENT_TOKEN:-}"; \
	if [ -z "$$url" ] && [ -f $(ENV_DIR)/.env ]; then url="$$(grep -E '^MODSYNC_SERVER_URL=' $(ENV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	if [ -z "$$token" ] && [ -f $(ENV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_CLIENT_TOKEN=' $(ENV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	PYTHONPATH=client/src python3 -c "from modsync_client.config import build_invite_url; import sys; print(build_invite_url(sys.argv[1] or '$(DEFAULT_MODSYNC_URL)', sys.argv[2]))" "$$url" "$$token"

wg-up: ## Start WireGuard tunnel service
	$(WG_COMPOSE) up -d

wg-down: ## Stop WireGuard tunnel service
	$(WG_COMPOSE) down

wg-status: ## Show WireGuard tunnel container status
	$(WG_COMPOSE) ps

prod-sync-dry: ## Preview production runtime sync from origin/main
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --dry-run

prod-sync: ## Sync production runtime code/configs from origin/main
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR)

prod-promote-mods-dry: ## Preview promoting dev modpack jars to production
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --dry-run

prod-promote-mods: ## Promote dev modpack jars to production
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods

prod-update: ## Stop prod mc, sync runtime from origin/main, and recreate prod stack
	$(REQUIRE_WG)
	$(PROD_COMPOSE) stop mc
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR)
	$(PROD_COMPOSE) up -d --build --force-recreate

prod-update-client: ## Promote client-only mods to prod and reload prod modsync-api
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --categories client-only --reload

chunky-progress: ## Display production Chunky pre-generation progress (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky progress

chunky-start: ## Start production Chunky chunk generation task (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky start

chunky-pause: ## Pause production Chunky generation task and save progress (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky pause

chunky-continue: ## Continue paused production Chunky generation task (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky continue

chunky-cancel: ## Stop and delete current production Chunky generation task (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky cancel

chunky-selection: ## Display current production Chunky shape and radius selection (requires ENV=prod)
	$(REQUIRE_PROD_ENV)
	$(PROD_COMPOSE) exec mc rcon-cli chunky selection

lint: ## Run Ruff and Pyright checks across the repository
	uv run ruff check .
	uv run pyright

test: ## Run server, bridge, per-mod, script, CI, modsync-api, and client unit tests
	python3 -m unittest discover -s server -p "test_sync*.py"
	python3 -m unittest discover -s server/mods/_bridge/tests -p "test_*.py" -v
	python3 -m unittest server/mods/*/test_sync.py
	python3 -m unittest discover -s scripts/tests -p "test_*.py" -v
	python3 -m unittest discover -s ci/tests -p "test_*.py" -v
	uv --directory modsync_api run pytest -v
	uv --directory client run pytest -v

client-build: ## Build standalone client binary via PyInstaller (host OS)
	cd client && uv sync --group dev && uv run pyinstaller modsync.spec --clean --noconfirm

client-e2e: ## Run cross-platform client E2E tests against built binary
	@if [ ! -d modsync_api/.venv ]; then uv --directory modsync_api sync; fi
	uv --directory client-e2e run pytest -v
