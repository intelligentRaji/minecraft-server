.DEFAULT_GOAL := help
.PHONY: help lint test build prod-modpack client-build client-e2e sidecar-e2e mods-build

MC_LOCAL_DIR ?= deploy/local
MC_PROD_DIR ?= deploy/prod
MC_WIREGUARD_DIR ?= deploy/wireguard

help: ## Show root targets and environment Makefile shortcuts
	@echo "Usage: make <target>"
	@echo ""
	@echo "Repository Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-24s %s\n", $$1, $$2}'
	@echo ""
	@echo "Environment Shortcuts (forward to MC_*_DIR / deploy/<env>/Makefile):"
	@echo "  local-<target>           Forward to $(MC_LOCAL_DIR)/Makefile"
	@echo "  prod-<target>            Forward to $(MC_PROD_DIR)/Makefile"
	@echo "  wg-<target>              Forward to $(MC_WIREGUARD_DIR)/Makefile"

local-%:
	@$(MAKE) --no-print-directory REPO_ROOT="$(CURDIR)" -C "$(MC_LOCAL_DIR)" $*

prod-%:
	@$(MAKE) --no-print-directory -C "$(MC_PROD_DIR)" $*

wg-%:
	@$(MAKE) --no-print-directory -C "$(MC_WIREGUARD_DIR)" $*

build: ## Build Docker images from source (IMAGES="mc-server modsync-api mc-ai-sidecar", TAG=dev)
	python3 -m builder build $(IMAGES) --tag $(or $(TAG),dev)

prod-modpack: ## Sync $(MC_PROD_DIR)/modpack from the lockfile in prod's pulled modsync-api image (DRY=1 previews)
	@image="$$(docker compose --project-directory $(MC_PROD_DIR) config --images | grep '/modsync-api:')" && \
	test -n "$$image" || { echo "ERROR: no modsync-api image in $(MC_PROD_DIR)/docker-compose.yml" >&2; exit 1; } && \
	python3 -m builder modpack sync --from-image "$$image" --modpack-dir $(MC_PROD_DIR)/modpack $(if $(DRY),--dry-run)

lint: ## Run Ruff and Pyright checks across the repository
	uv run ruff check .
	uv run pyright

test: ## Run server, bridge, per-mod, datapack, CI, modsync-api, and client unit tests
	python3 -m unittest discover -s server/sync_mods/tests -p "test_*.py" -v
	python3 -m unittest discover -s server/sync_mod_configurations/tests -p "test_*.py" -v
	uv --directory server run --no-sync python -m unittest discover -s mods/_bridge/tests -p "test_*.py" -v
	cd server && uv run --no-sync python -m unittest mods/*/test_sync.py
	uv --directory server run --no-sync python -m unittest discover -s sync_datapacks/tests -p "test_*.py" -v
	uv --directory server run --no-sync python -m unittest discover -s datapacks/_bridge/tests -p "test_*.py" -v
	cd server && uv run --no-sync python -m unittest datapacks/*/test_sync.py
	python3 -m unittest discover -s ci/tests -p "test_*.py" -v
	python3 -m unittest discover -s builder/tests -p "test_*.py" -v
	uv --directory modsync_api run pytest -v
	uv --directory mc-ai-sidecar run pytest -v
	uv --directory client run pytest -v

client-build: ## Build standalone client binary via PyInstaller (host OS)
	cd client && uv sync --group dev && uv run pyinstaller modsync.spec --clean --noconfirm

client-e2e: ## Run cross-platform client E2E tests against built binary
	@if [ ! -d modsync_api/.venv ]; then uv --directory modsync_api sync; fi
	uv --directory client-e2e run pytest -v

sidecar-e2e: ## Run Docker container E2E tests for mc-ai-sidecar
	uv --directory mc-ai-sidecar-e2e run pytest -v

mods-build: ## Build and test Forge 1.20.1 server-only mods under mods/ via JDK 17 container
	docker run --rm --user $$(id -u):$$(id -g) -v "$(CURDIR)/mods:/workspace" -v mc-forge-gradle-cache:/home/gradle/.gradle -w /workspace gradle:8.8-jdk17 ./gradlew build --no-daemon
