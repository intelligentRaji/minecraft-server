.PHONY: help up down restart reload logs modsync-logs status sync-dry lint test client-build client-e2e invite-link \
	wg-up wg-down wg-status \
	prod-status prod-logs prod-modsync-logs prod-sync-dry prod-sync prod-promote-mods-dry prod-promote-mods \
	prod-reload prod-invite-link prod-up prod-down prod-restart prod-update prod-update-client \
	prod-chunky-progress prod-chunky-start prod-chunky-pause prod-chunky-continue prod-chunky-cancel prod-chunky-selection

DEV_DIR ?= deploy/dev
COMPOSE := docker compose -f deploy/dev/docker-compose.yml --env-file $(DEV_DIR)/.env
PROD_DIR ?= deploy/prod
PROD_COMPOSE := docker compose -f $(PROD_DIR)/runtime/docker-compose.yml --env-file $(PROD_DIR)/.env
WG_COMPOSE := docker compose -f deploy/wireguard/docker-compose.yml

help: ## Show this help message
	@echo "Usage: make [target]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

up: ## Start dev Minecraft server + dev ModSync API
	$(COMPOSE) up -d --build

down: ## Stop dev server stack
	$(COMPOSE) down

restart: ## Ensure dev modsync-api is running and restart dev Minecraft server (syncs server mods & configs)
	$(COMPOSE) up -d --wait modsync-api
	$(COMPOSE) restart mc

reload: ## Refresh dev modsync-api manifest (pushes WS update only if server-client changed)
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(DEV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	curl -fsS -X POST -H "X-Admin-Token: $$token" http://127.0.0.1:8081/api/reload && echo ""

logs: ## Follow dev Minecraft server logs in real-time
	$(COMPOSE) logs -f mc

modsync-logs: ## Follow dev ModSync API logs in real-time
	$(COMPOSE) logs -f modsync-api

status: ## Show dev container status
	$(COMPOSE) ps

sync-dry: ## Preview server mod synchronization without modifying files
	python3 server/sync_mods.py --dry-run --skip-api

invite-link: ## Print dev modsync:// invite link from $(DEV_DIR)/.env (MODSYNC_SERVER_URL + MODSYNC_CLIENT_TOKEN)
	@url="$${MODSYNC_SERVER_URL:-}"; token="$${MODSYNC_CLIENT_TOKEN:-}"; \
	if [ -z "$$url" ] && [ -f $(DEV_DIR)/.env ]; then url="$$(grep -E '^MODSYNC_SERVER_URL=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	if [ -z "$$token" ] && [ -f $(DEV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_CLIENT_TOKEN=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	PYTHONPATH=client/src python3 -c "from modsync_client.config import build_invite_url; import sys; print(build_invite_url(sys.argv[1] or 'http://localhost:8081', sys.argv[2]))" "$$url" "$$token"

wg-up: ## Start WireGuard tunnel service
	$(WG_COMPOSE) up -d

wg-down: ## Stop WireGuard tunnel service
	$(WG_COMPOSE) down

wg-status: ## Show WireGuard tunnel container status
	$(WG_COMPOSE) ps

prod-status: ## Show production container status
	$(PROD_COMPOSE) ps

prod-logs: ## Follow production Minecraft server logs in real-time
	$(PROD_COMPOSE) logs -f mc

prod-modsync-logs: ## Follow production ModSync API logs in real-time
	$(PROD_COMPOSE) logs -f modsync-api

prod-sync-dry: ## Preview production runtime sync from origin/main
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --dry-run

prod-sync: ## Sync production runtime code/configs from origin/main
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR)

prod-promote-mods-dry: ## Preview promoting modpack jars to production
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --dry-run

prod-promote-mods: ## Promote modpack jars to production
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods

prod-reload: ## Refresh production modsync-api manifest (pushes WS update only if server-client changed)
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(PROD_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	curl -fsS -X POST -H "X-Admin-Token: $$token" http://127.0.0.1:8080/api/reload && echo ""

prod-invite-link: ## Print production modsync:// invite link from $(PROD_DIR)/.env
	@url="$${MODSYNC_SERVER_URL:-}"; token="$${MODSYNC_CLIENT_TOKEN:-}"; \
	if [ -z "$$url" ] && [ -f $(PROD_DIR)/.env ]; then url="$$(grep -E '^MODSYNC_SERVER_URL=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	if [ -z "$$token" ] && [ -f $(PROD_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_CLIENT_TOKEN=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	PYTHONPATH=client/src python3 -c "from modsync_client.config import build_invite_url; import sys; print(build_invite_url(sys.argv[1] or 'http://localhost:8080', sys.argv[2]))" "$$url" "$$token"

prod-up: ## Verify WireGuard wg0 is healthy and start production stack
	@docker inspect -f '{{.State.Health.Status}}' mc-wireguard-tunnel 2>/dev/null | grep -qx healthy || { echo "ERROR: mc-wireguard-tunnel is not healthy (run 'make wg-up' first)." >&2; exit 1; }
	$(PROD_COMPOSE) up -d --build

prod-down: ## Stop production stack
	$(PROD_COMPOSE) down

prod-restart: ## Ensure production modsync-api is running and restart production Minecraft server
	@docker inspect -f '{{.State.Health.Status}}' mc-wireguard-tunnel 2>/dev/null | grep -qx healthy || { echo "ERROR: mc-wireguard-tunnel is not healthy (run 'make wg-up' first)." >&2; exit 1; }
	$(PROD_COMPOSE) up -d --wait modsync-api
	$(PROD_COMPOSE) restart mc

prod-update: ## Stop prod mc, sync runtime from origin/main, and recreate prod stack
	@docker inspect -f '{{.State.Health.Status}}' mc-wireguard-tunnel 2>/dev/null | grep -qx healthy || { echo "ERROR: mc-wireguard-tunnel is not healthy (run 'make wg-up' first)." >&2; exit 1; }
	$(PROD_COMPOSE) stop mc
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR)
	$(PROD_COMPOSE) up -d --build --force-recreate

prod-update-client: ## Promote client-only mods to prod and reload prod modsync-api
	python3 scripts/sync_prod.py --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --categories client-only --reload

prod-chunky-progress: ## Display production Chunky pre-generation progress
	$(PROD_COMPOSE) exec mc rcon-cli chunky progress

prod-chunky-start: ## Start production Chunky chunk generation task
	$(PROD_COMPOSE) exec mc rcon-cli chunky start

prod-chunky-pause: ## Pause production Chunky generation task and save progress
	$(PROD_COMPOSE) exec mc rcon-cli chunky pause

prod-chunky-continue: ## Continue paused production Chunky generation task
	$(PROD_COMPOSE) exec mc rcon-cli chunky continue

prod-chunky-cancel: ## Stop and delete current production Chunky generation task
	$(PROD_COMPOSE) exec mc rcon-cli chunky cancel

prod-chunky-selection: ## Display current production Chunky shape and radius selection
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
