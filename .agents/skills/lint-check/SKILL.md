---
name: lint-check
description: Agent lint guide mapping file types to their corresponding linters, type checkers, and syntax validators. Use whenever running lint or verifying modified files.
---

# Lint & Static Check Reference

Run the checks matching every modified file type and resolve any reported errors or warnings.

| File Type | Check Command(s) | Notes |
| :--- | :--- | :--- |
| **Python (`*.py`, `*.spec`)** | `uv run --no-sync ruff check .` (or `uv run --no-sync ruff check <paths>` / `make lint`)<br>`uv run --no-sync pyright` (or `uv run --no-sync pyright <paths>`)<br>`python3 -m py_compile <paths>` (for standalone scripts or `.spec` files without tests) | Ruff checks lint, import order, and annotations (including `.spec`); Pyright performs static type and narrowing checks. |
| **Docker Compose (`docker-compose*.yml`)** | `docker compose -f docker-compose.yml --env-file .env.example config --quiet`<br>`docker compose -f docker-compose.yml -f docker-compose.local.yml --env-file .env.example config --quiet`<br>`docker compose -f docker-compose.wireguard.yml config --quiet` | Validates compose syntax and variable interpolation for image-based, local-build, and WireGuard stacks. |
