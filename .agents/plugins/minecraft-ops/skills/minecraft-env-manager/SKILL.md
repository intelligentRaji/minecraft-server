---
name: minecraft-env-manager
description: >-
  Resolve target Minecraft environment (local/dev vs. prod/live), verify environment
  capabilities (dev-only vs. prod-capable), inspect stack status, and run live
  in-game or lifecycle operations safely. Activate whenever the target environment
  is unspecified, when checking prod vs. dev feasibility, or for ad-hoc server
  admin tasks (e.g., give items, whitelist, save, logs, status).
---

# Minecraft Environment & Admin Operations Runbook

Routing and operations runbook for choosing cleanly between `local` (dev) and `prod` (live), handling actions that belong in `minecraft-dev` (`local`), and executing live server administration via `minecraft-ops`.

---

## 1. Environment Matrix

| Environment | Directory | Containers | Images & Config Source | Lockfile Check |
| :--- | :--- | :--- | :--- | :--- |
| **`local`** *(dev / test)* | `deploy/local/` | `mc-forge-local` (`25566`), `mc-modsync-api-local` (`8081`) | `:dev` images built locally via `make build`; mounts `server/mods/` live at `/opt/mc-sync/mod_configs:ro` | `warn` |
| **`prod`** *(live / production)* | `deploy/prod/` | `mc-forge-server` (`25565`), `mc-modsync-api` (`8080`) | `:prod` images pulled from GHCR; `server/mods/` and `modpack.lock.json` are baked into images | `strict` |
| **`wireguard`** *(tunnel)* | `deploy/wireguard/` | `mc-wireguard-tunnel` | `linuxserver/wireguard` | — |

Inspect live container states across all environments (without reading `.env` secrets) via:

```bash
python3 .agents/plugins/minecraft-ops/skills/minecraft-env-manager/scripts/env_status.py
```

---

## 2. Mandatory Environment Resolution Protocol

Follow these steps **before** running any environment-scoped command, skill, or file change:

### Step 1: Require an Explicit Environment
- **Explicit target in prompt:** Use `local` only if the user explicitly refers to `local`, `dev`, `test`, or `mc-forge-local`. Use `prod` only if the user explicitly refers to `prod`, `production`, `live`, or `mc-forge-server`.
- **Unspecified target:** If the user does **not** explicitly name the target environment (e.g., *"give Wakaria 25 diamonds"*, *"check who is online"*, *"grant Steve `/tp`"*, *"restart the server"*), **ask the user which environment (`local` or `prod`) to target before acting**. Never guess or silently default to `local`.

### Step 2: Check Capability Matrix (`prod` vs. `local` / Dev-Only)

| Operation Category | `local` (Dev) | `prod` (Live) | Plugin / Skill |
| :--- | :--- | :--- | :--- |
| **Live RCON admin** (`give`, `tp`, `gamemode`, `whitelist`, `time`, `weather`, `say`, `list`, `save-all`, `chunky-*`) | Autonomous | Allowed *(confirm disruptive cmds)* | `minecraft-ops` -> **`minecraft-rcon`** (`--env <local\|prod>`) |
| **Roles & LuckPerms** (`owner`/`admin`/`moderator`/`player`, `lp` nodes, audit) | Autonomous | Allowed *(live, zero restart)* | `minecraft-ops` -> **`minecraft-role-manager`** / **`minecraft-permission-manager`** (`--env <local\|prod>`) |
| **Stack status & logs** (`status`, `logs`, `modsync-logs`, `sync-mods-dry`, `invite-link`) | Autonomous | Allowed (read-only) | `make local-<cmd>` / `cd deploy/prod && make <cmd>` |
| **Container lifecycle** (`up`, `down`, `restart`, `reload`, `pull`, `update`) | Autonomous | **Confirm first** (`list` + `save-all` before restart/update) | `make local-<cmd>` / `cd deploy/prod && make <cmd>` |
| **Static mod configs** (`server/mods/<slug>/configs/`, `sync.py`, `test_sync.py`, onboarding/removing mod slices) | **Dev-only** (`server/mods/<slug>/` + `make local-restart`) | **Cannot edit directly on `prod`** *(baked into `mc-server:prod`)* | `minecraft-dev` -> **`minecraft-mod-harness-manager`** |
| **Modpack changes** (add/remove/upgrade/patch `.jar`s, `modpack.lock.json`, `assets/mods/`) | **Dev-only** (`deploy/local/modpack/` + `make local-lock`) | **Cannot edit directly on `prod`** *(strict lockfile baked into `modsync-api:prod`)* | `minecraft-dev` -> **`minecraft-mod-manager`** |
| **Source edits, builds & tests** (`server/`, `modsync_api/`, `client/`, `builder/`, `make build`, `make test`, `make lint`) | **Dev-only** | **N/A** | Repo root (`make build`, `make test`, `make lint`) |
| **Published `prod` rollout & Drive sync** (`make pull`, `make prod-modpack`, `make update`, `sync_mods_drive.py`) | — | **Confirm first** *(only after changes merge to `main` and CI pushes `:prod`)* | Root `Makefile` / `deploy/prod/Makefile` / **`minecraft-gdrive-sync`** |

### Step 3: Static vs. Live Evaluation & Dev-Only Fallback on `prod`
When the user requests a change on `prod` (e.g., changing a mod setting, rule, or behavior), **first determine whether it requires a static/dev-only change or can be applied live**:

1. **Evaluate static vs. live:**
   - Check whether the change can be performed dynamically via live commands (`minecraft-rcon` `gamerule`/mod commands, `minecraft-permission-manager` LuckPerms nodes, `minecraft-role-manager`) vs. requiring edits to `server/mods/<slug>/configs/` (check the target mod's harness on demand via `minecraft-mod-harness-manager`), `deploy/local/modpack/`, or source code.
2. **If it can be done dynamically/live (no static config or modpack edits):**
   - Proceed on `prod` using the appropriate `minecraft-ops` skill (`minecraft-rcon`, `minecraft-permission-manager`, `minecraft-role-manager`), following `prod` confirmation guardrails for disruptive commands.
3. **If it must be implemented statically (or is dev-only):**
   - Do **not** edit `deploy/prod/data/` or `deploy/prod/modpack/`.
   - Tell the user that this change must be done in `local` (dev) because `prod` runs immutable baked images (`mc-server:prod` and `modsync-api:prod` with `MODSYNC_LOCKFILE_CHECK=strict`) from `main`, and **ask**:
     > *"This change must be done in static config on the `local` (dev) environment first. Would you like me to make and validate it in `local`?"*
   - Only proceed in `local` (dev) after the user confirms, then follow **Section 3** below.

---

## 3. How Dev-Only Tasks Work (and Reach `prod`)

### A. Managing Static Mod Configurations (`minecraft-dev`)
1. Activate **`minecraft-mod-harness-manager`** and read `server/mods/<slug>/AGENTS.md` + `server/mods/<slug>/.agents/skills/<slug>-config/SKILL.md` (only for the target `<slug>`).
2. Edit files in `server/mods/<slug>/configs/` (never in `deploy/local/data/` or `deploy/prod/data/`).
3. Verify with `python3 -m unittest server/mods/<slug>/test_sync.py -v` and `python3 server/mods/<slug>/sync.py --dry-run`.
4. Apply & test on `local`: `make local-restart` (mounts `server/mods/` live at `/opt/mc-sync/mod_configs:ro`) and check `make local-logs`.
5. **Promoting to `prod`:** Commit and merge to `main` so CI rebuilds `mc-server:prod`, then (with user confirmation) run `cd deploy/prod && make pull`, check `list` + `save-all` via `minecraft-rcon --env prod`, and run `cd deploy/prod && make update`.

### B. Installing, Updating, or Removing Mods (`minecraft-dev`)
1. Activate **`minecraft-mod-manager`** to query Modrinth, place `.jar`s into `deploy/local/modpack/<category>/`, validate on `local` (`make local-restart` or `make local-reload` + `make local-logs`), and run `make local-lock`.
2. Activate **`minecraft-mod-harness-manager`** to onboard or remove `server/mods/<slug>/` when server mods change.
3. **Promoting to `prod`:** Commit `modpack.lock.json` and `server/mods/` changes, merge to `main` so CI rebuilds `:prod` images, then (with user confirmation) run `cd deploy/prod && make pull`, `make prod-modpack DRY=1 && make prod-modpack`, `cd deploy/prod && make update`, and optionally **`minecraft-gdrive-sync`** (`--env prod`).

### C. Core `server.properties` Settings
- Edit environment variables in `deploy/local/docker-compose.yml` / `deploy/local/.env` (`local`) or `deploy/prod/docker-compose.yml` / `deploy/prod/.env` (`prod`)—never edit `data/server.properties` directly, and never read `.env` secrets.

---

## 4. Ad-Hoc Live Admin Tasks Cheat-Sheet (`local` or `prod`)

Once the target environment (`local` or `prod`) is confirmed:

| Task | Skill & Command |
| :--- | :--- |
| **Give item(s) to player** | **`minecraft-rcon`** (`--env <env>`): `"give <player> <item_id> [count]"` (e.g. `"give Wakaria minecraft:diamond 25"`) |
| **Check online players** | **`minecraft-rcon`** (`--env <env>`): `"list"` |
| **Broadcast message** | **`minecraft-rcon`** (`--env <env>`): `"say <message>"` |
| **Teleport / gamemode** | **`minecraft-rcon`** (`--env <env>`): `"tp <target> <dest>"`, `"gamemode <mode> <player>"` |
| **Whitelist management** | **`minecraft-rcon`** (`--env <env>`): `"whitelist list"`, `"whitelist add <player>"`, `"whitelist remove <player>"` |
| **Time / weather / save** | **`minecraft-rcon`** (`--env <env>`): `"time set day"`, `"weather clear"`, `"save-all"` |
| **Assign / revoke roles** | **`minecraft-role-manager`** (`--env <env>`) |
| **Grant / audit permissions** | **`minecraft-permission-manager`** (`--env <env>`) |
| **Check container status / logs** | `make local-status` / `make local-logs` (`local`) or `cd deploy/prod && make status` / `make logs` (`prod`) |
