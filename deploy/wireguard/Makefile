.DEFAULT_GOAL := help
.PHONY: help up down restart logs status

WG_DIR := $(patsubst %/,%,$(dir $(abspath $(lastword $(MAKEFILE_LIST)))))
COMPOSE := docker compose -f $(WG_DIR)/docker-compose.yml

help: ## Show WireGuard targets (run here or via 'make wg-<target>' from repo root)
	@echo "Usage: make [target]  (or 'make wg-<target>' from repo root)"
	@echo ""
	@echo "WireGuard Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'

up: ## Start WireGuard tunnel service
	$(COMPOSE) up -d

down: ## Stop WireGuard tunnel service
	$(COMPOSE) down

restart: ## Restart WireGuard tunnel service
	$(COMPOSE) restart wireguard

logs: ## Follow WireGuard tunnel logs in real-time
	$(COMPOSE) logs -f wireguard

status: ## Show WireGuard tunnel container status
	$(COMPOSE) ps
