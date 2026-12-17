# Repository Agent Guidelines

## Git Branching Discipline
- **Never commit directly to `main` or `develop`:** Always work on a dedicated branch following `project-branch-conventions` and integrate changes via Pull Request.
- **Respect parent integration branches:** Avoid committing task work directly to an `initiative/*`, `epic/*`, or `sub-epic/*` branch without a dedicated task branch.

## Production & Secrets Guardrail
- **Never Touch Production or Secrets Unprompted:** Never read or commit `.env` secret files (`deploy/prod/.env`, `deploy/local/.env`, `.env`), never hand-edit `deploy/prod/` runtime/config files, never push unreviewed changes to `prod`, and never run commands against `prod` (`mc-forge-server`, `--env prod`, `make prod-*`, `cd deploy/prod && make ...`) unless **explicitly requested by the user** (or after asking and receiving explicit user approval; see `minecraft-server-operations.md`).

## Pre-Completion Verification
- **Always run linters at the end of the turn** after creating or modifying files before presenting your final response.

## ModSync Client Versioning
- **Verify Before Push / PR (Not on Every Edit):** Do **not** bump the ModSync client version on every edit or agent turn. Instead, **before pushing a branch or opening a PR** that modifies shipped client files (`client/src/**`, `client/modsync.spec`, `client/installer.iss`, or `client/pyproject.toml`), activate the `client-version-bump` skill and verify whether release tag `client-v<version>` already exists (`python3 -m ci check-client-version`).
- **Bump Once per Release Cycle:** If `client-v<version>` already exists, bump the version together across `client/pyproject.toml`, `client/src/modsync_client/__init__.py`, and `client/uv.lock`. If the version is already ahead of existing `client-v*` tags (unreleased), **do not bump it again**.
- **Non-Shipped Edits:** Test-only, docs, or agent-rule changes (`client/tests/**`, `client/README.md`, `client-e2e/**`) do not require a version bump.
