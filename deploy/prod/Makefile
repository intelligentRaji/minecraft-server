.DEFAULT_GOAL := help
.PHONY: help up down restart reload logs modsync-logs status sync-mods-dry invite-link \
	sync-dry sync promote-mods-dry promote-mods update update-client \
	chunky-progress chunky-start chunky-pause chunky-continue chunky-cancel chunky-selection

MAKEFILE_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
REPO_ROOT := $(abspath $(MAKEFILE_DIR)/../..)
PROD_DIR ?= $(MAKEFILE_DIR)
DEV_DIR ?= $(REPO_ROOT)/deploy/dev
COMPOSE := docker compose -f $(PROD_DIR)/runtime/docker-compose.yml --env-file $(PROD_DIR)/.env

define REQUIRE_WG
	@docker inspect -f '{{.State.Health.Status}}' mc-wireguard-tunnel 2>/dev/null | grep -qx healthy || { echo "ERROR: mc-wireguard-tunnel is not healthy (run 'make wg-up' first)." >&2; exit 1; }
endef

help: ## Show prod targets (run here or via 'make prod-<target>' from repo root)
	@echo "Usage: make [target]  (or 'make prod-<target>' from repo root)"
	@echo ""
	@echo "Prod Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

up: ## Verify WireGuard wg0 is healthy and start production stack
	$(REQUIRE_WG)
	$(COMPOSE) up -d --build

down: ## Stop production stack
	$(COMPOSE) down

restart: ## Ensure production modsync-api is running and restart production Minecraft server
	$(REQUIRE_WG)
	$(COMPOSE) up -d --wait modsync-api
	$(COMPOSE) restart mc

reload: ## Refresh production modsync-api manifest (pushes WS update only if server-client changed)
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(PROD_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	curl -fsS -X POST -H "X-Admin-Token: $$token" http://127.0.0.1:8080/api/reload && echo ""

logs: ## Follow production Minecraft server logs in real-time
	$(COMPOSE) logs -f mc

modsync-logs: ## Follow production ModSync API logs in real-time
	$(COMPOSE) logs -f modsync-api

status: ## Show production container status
	$(COMPOSE) ps

sync-mods-dry: ## Preview production mod jar sync into data/mods/ without modifying files
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(PROD_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	MODSYNC_ADMIN_TOKEN="$$token" PYTHONPATH=$(REPO_ROOT)/server python3 -m sync_mods --dry-run --data-dir $(PROD_DIR)/data --modsync-url http://127.0.0.1:8080

invite-link: ## Print production modsync:// invite link from deploy/prod/.env
	@url="$${MODSYNC_SERVER_URL:-}"; token="$${MODSYNC_CLIENT_TOKEN:-}"; \
	if [ -z "$$url" ] && [ -f $(PROD_DIR)/.env ]; then url="$$(grep -E '^MODSYNC_SERVER_URL=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	if [ -z "$$token" ] && [ -f $(PROD_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_CLIENT_TOKEN=' $(PROD_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	PYTHONPATH=$(REPO_ROOT)/client/src python3 -c "from modsync_client.config import build_invite_url; import sys; print(build_invite_url(sys.argv[1] or 'http://localhost:8080', sys.argv[2]))" "$$url" "$$token"

sync-dry: ## Preview production runtime sync from origin/main
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR) --dry-run

sync: ## Sync production runtime code/configs from origin/main
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR)

promote-mods-dry: ## Preview promoting dev modpack jars to production
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --dry-run

promote-mods: ## Promote dev modpack jars to production
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods

update: ## Stop prod mc, sync runtime from origin/main, and recreate prod stack
	$(REQUIRE_WG)
	$(COMPOSE) stop mc
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR)
	$(COMPOSE) up -d --build --force-recreate

update-client: ## Promote client-only mods to prod and reload prod modsync-api
	PYTHONPATH=$(REPO_ROOT) python3 -m ci sync-prod --prod-dir $(PROD_DIR) --source-modpack-dir $(DEV_DIR)/modpack --promote-mods --categories client-only --reload

chunky-progress: ## Display production Chunky pre-generation progress
	$(COMPOSE) exec mc rcon-cli chunky progress

chunky-start: ## Start production Chunky chunk generation task
	$(COMPOSE) exec mc rcon-cli chunky start

chunky-pause: ## Pause production Chunky generation task and save progress
	$(COMPOSE) exec mc rcon-cli chunky pause

chunky-continue: ## Continue paused production Chunky generation task
	$(COMPOSE) exec mc rcon-cli chunky continue

chunky-cancel: ## Stop and delete current production Chunky generation task
	$(COMPOSE) exec mc rcon-cli chunky cancel

chunky-selection: ## Display current production Chunky shape and radius selection
	$(COMPOSE) exec mc rcon-cli chunky selection
