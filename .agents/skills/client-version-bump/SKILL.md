---
name: client-version-bump
description: >-
  Guides when and how to bump the ModSync client version across client/pyproject.toml,
  client/src/modsync_client/__init__.py, and client/uv.lock before pushing a branch or
  opening a PR, and how to verify version sync with `python3 -m ci check-client-version`.
  Activate before pushing/opening a PR with shipped ModSync client changes, or when
  bumping or releasing a new ModSync client version.
---

# ModSync Client Version Bump Guide

The ModSync client release pipeline (`.github/workflows/release-client.yml`) publishes a new GitHub Release (`client-v<version>`) on merge to `main` **only when `client-v<version>` does not already exist as a git tag**. This skill defines when a bump is required and how to apply it cleanly.

---

## 1. When to Bump (and When NOT to Bump)

### Bump **before pushing or opening a PR** when ALL of the following are true:
1. The branch modifies at least one **shipped client file**:
   - `client/src/**`
   - `client/pyproject.toml`
   - `client/modsync.spec`
   - `client/installer.iss`
2. The git tag for the current version (`client-v<version>`) **already exists** (meaning the current version has already been released).

### Do **NOT** bump when ANY of the following is true:
- **Mid-task / on every edit:** Never bump the version on every local edit or agent turn. Wait until you are ready to push or open a PR.
- **Already bumped in this release cycle:** If tag `client-v<version>` does **not** exist yet (e.g., an earlier commit or PR on `develop` already bumped `0.1.5` → `0.1.6` for the upcoming release), **do not bump it again**.
- **Non-shipped edits only:** Changes limited to `client/tests/**`, `client/README.md`, `client/.agents/**`, or `client-e2e/**` do not ship a new binary and do not require a bump.

---

## 2. How to Check Whether a Bump Is Needed

Run the CI guard locally from the repository root:

```bash
git fetch --tags origin
git tag -l "client-v*" --sort=-v:refname | head -n 5
python3 -m ci check-client-version
```

- Compare the version in `client/pyproject.toml` against the latest `client-v*` tag.
- If `client-v<version>` already exists and shipped client files changed, bump the version using SemVer:
  - **Patch** (`0.1.5` → `0.1.6`): Bug fixes, stability/packaging fixes, internal refactors.
  - **Minor** (`0.1.5` → `0.2.0`): New user-facing features, CLI flags, or tray actions.
  - **Major** (`0.1.5` → `1.0.0`): Breaking config/protocol changes.

---

## 3. Files to Update Together

Update the version string in **all three** files identically:

1. `client/pyproject.toml` → `[project] version = "<new_version>"`
2. `client/src/modsync_client/__init__.py` → `__version__ = "<new_version>"`
3. `client/uv.lock` → `[[package]]` block for `name = "modsync-client"` → `version = "<new_version>"`

> **Note:** `client/installer.iss` and `client/modsync.spec` read the version dynamically at build time from `client/pyproject.toml` / `--version`; do not hardcode versions in them.

---

## 4. Verification

After updating all three files, run:

```bash
python3 -m ci check-client-version
uv --directory client run --no-sync pytest -q
uv run --no-sync ruff check client/
uv run --no-sync pyright client/
```

All four checks must pass with zero errors before pushing or opening the PR.
