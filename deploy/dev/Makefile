.DEFAULT_GOAL := help
.PHONY: help up down restart reload logs modsync-logs status sync-dry invite-link

DEV_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
REPO_ROOT := $(abspath $(DEV_DIR)/../..)
COMPOSE := docker compose -f $(DEV_DIR)/docker-compose.yml --env-file $(DEV_DIR)/.env

help: ## Show dev targets (run here or via 'make dev-<target>' from repo root)
	@echo "Usage: make [target]  (or 'make dev-<target>' from repo root)"
	@echo ""
	@echo "Dev Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

up: ## Start dev Minecraft server + dev ModSync API
	$(COMPOSE) up -d --build

down: ## Stop dev server stack
	$(COMPOSE) down

restart: ## Ensure dev modsync-api is running and restart dev Minecraft server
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

sync-dry: ## Preview dev server mod synchronization against dev modsync-api without modifying files
	@token="$${MODSYNC_ADMIN_TOKEN:-}"; \
	if [ -z "$$token" ] && [ -f $(DEV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_ADMIN_TOKEN=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	MODSYNC_ADMIN_TOKEN="$$token" PYTHONPATH=$(REPO_ROOT)/server python3 -m sync_mods --dry-run --data-dir $(DEV_DIR)/data --modsync-url http://127.0.0.1:8081

invite-link: ## Print dev modsync:// invite link from deploy/dev/.env
	@url="$${MODSYNC_SERVER_URL:-}"; token="$${MODSYNC_CLIENT_TOKEN:-}"; \
	if [ -z "$$url" ] && [ -f $(DEV_DIR)/.env ]; then url="$$(grep -E '^MODSYNC_SERVER_URL=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	if [ -z "$$token" ] && [ -f $(DEV_DIR)/.env ]; then token="$$(grep -E '^MODSYNC_CLIENT_TOKEN=' $(DEV_DIR)/.env | head -n1 | cut -d= -f2-)"; fi; \
	PYTHONPATH=$(REPO_ROOT)/client/src python3 -c "from modsync_client.config import build_invite_url; import sys; print(build_invite_url(sys.argv[1] or 'http://localhost:8081', sys.argv[2]))" "$$url" "$$token"
