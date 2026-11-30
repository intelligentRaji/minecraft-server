.DEFAULT_GOAL := help
.PHONY: help lint test client-build client-e2e

MC_PROD_DIR ?= deploy/prod
MC_LOCAL_DIR ?= deploy/local
MC_WG_DIR ?= deploy/wireguard

help: ## Show root targets and environment Makefile shortcuts
	@echo "Usage: make <target>"
	@echo ""
	@echo "Repository Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'
	@echo ""
	@echo "Environment Shortcuts (forward to MC_*_DIR / deploy/<env>/Makefile):"
	@echo "  local-<target>           Forward to $(MC_LOCAL_DIR)/Makefile"
	@echo "  prod-<target>            Forward to $(MC_PROD_DIR)/Makefile"
	@echo "  wg-<target>              Forward to $(MC_WG_DIR)/Makefile"

local-%:
	@$(MAKE) --no-print-directory REPO_ROOT="$(CURDIR)" -C "$(MC_LOCAL_DIR)" $*

prod-%:
	@$(MAKE) --no-print-directory REPO_ROOT="$(CURDIR)" LOCAL_DIR="$(abspath $(MC_LOCAL_DIR))" -C "$(MC_PROD_DIR)" $*

wg-%:
	@$(MAKE) --no-print-directory -C "$(MC_WG_DIR)" $*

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
