---
trigger: always_on
description: Declarative invariants for Minecraft server operations, permissions, and chat formatting
---

# Minecraft Server Operations & Plugin Architecture

### Environment Resolution & Dev-Only Fallback
- **Never Guess Target Environment:** If the user does not explicitly specify `local` (`dev`) or `prod` (`live`) for an environment-scoped task (RCON commands, roles, permissions, logs, status, restarts), **ask the user which environment to target** before acting. Activate **`minecraft-env-manager`** for the environment matrix and status checks, and always pass `--env local` or `--env prod` explicitly.
- **Dev-Only vs. Prod-Capable Boundaries:** Live RCON commands, roles, permissions, stack status/logs, and rollouts of already-published images work on `prod`. Modifying static mod configs (`server/mods/<slug>/configs/`), managing server datapacks (`server/datapacks/<slug>/`), changing the modpack (`deploy/local/modpack/`, `modpack.lock.json`), onboarding/removing mod or datapack harnesses, and building images (`make build`) belong in `minecraft-dev` (**dev-only / `local`**) and cannot be done directly on `prod`.
- **Ask Before Falling Back to Dev:** When a user requests a change on `prod` (e.g., altering mod behavior, permissions, or settings), first determine whether it must be implemented statically (`server/mods/<slug>/configs/`, `modpack/`, `make build`) or can be executed live (`minecraft-rcon`, LuckPerms, `gamerule`):
  - **If static/dev-only:** Tell the user why `prod` blocks direct edits (baked `:prod` images + `MODSYNC_LOCKFILE_CHECK=strict`) and that it must be done in `local` (dev), and **ask whether they would like to do it in `local` instead**.
  - **If live-capable:** Proceed on `prod` (respecting `prod` confirmation guardrails for disruptive commands).

### Zero-Downtime & Restart Discipline
- **Live Changes First:** Never restart or stop `mc-forge-server` (`prod`) or `mc-forge-local` (`local`) for live-capable changes (LuckPerms groups/permissions, scoreboard teams, `op`/`deop`, gamerules, or whitelist updates).
- **When Restarts Are Valid:** Only restart `mc` when server mods (`server-only` / `server-client` synced from `modsync-api` into `data/mods/`) or startup-only configs (`server.properties`, `deploy/local/docker-compose.yml`, `deploy/prod/docker-compose.yml`, non-reloadable mod configs in `server/mods/<slug>/configs/`) change.
- **Core `server.properties` Source of Truth:** Edit `server.properties` keys via environment variables in `deploy/local/docker-compose.yml` / `deploy/local/.env` (`local`) or `deploy/prod/docker-compose.yml` / `deploy/prod/.env` (`prod`). `itzg/minecraft-server` regenerates `server.properties` on startup—never edit `deploy/local/data/server.properties` or `deploy/prod/data/server.properties` directly.

### Production Isolation & Secret Guardrails
- **Production Workflow & Isolation:** `deploy/prod/` runs published GHCR images (`mc-server:prod`, `modsync-api:prod`) with `MODSYNC_LOCKFILE_CHECK=strict`. Never hand-edit `deploy/prod/modpack/` or `deploy/prod/data/` config files; prod modpack updates are reconciled from the pulled `modsync-api` image via `make prod-modpack` and rolled out via `cd deploy/prod && make update` after merging changes to `main`.
- **Never Read `.env` Secret Files:** Do not inspect or read `deploy/prod/.env`, `deploy/local/.env`, or `.env` secret values.

### Environment-Scoped Restarts & Disruptive Action Guardrails
- **Local (`mc-forge-local`) Autonomous Operations Allowed:** Agents may autonomously run `make build`, `make local-up`, `make local-down`, `make local-restart`, `make local-reload`, `make local-logs`, `make local-status`, `make local-lock`, and `make local-sync-modpack` on `local` (`mc-forge-local`) when developing and validating mod or configuration changes.
- **Prod (`mc-forge-server`) Explicit Confirmation:** Obtain user confirmation before running `stop`, `kick`, `ban`, `whitelist off`, `make prod-modpack`, or starting/restarting/stopping/updating `mc-forge-server` (`cd deploy/prod && make pull|up|restart|update|down|reload`).
- **Prod Pre-Check:** When players may be online on `prod`, check `list` and run `save-all` via `minecraft-rcon` (`--env prod`) before any planned container restart or update.

### Skill & Script Decoupling
- **Single-Domain Scripts:** Keep each skill's scripts focused strictly on its own domain (e.g., data lookup or single-purpose execution).
- **Skill Handoffs Over Imports:** Never import Python functions across different skills; skills must hand off to one another by activating the target skill (e.g., `minecraft-role-manager` $\rightarrow$ `minecraft-rcon`).

### Permissions, Chat & Clan Tag Invariants
- **LuckPerms as Single Source of Truth:** `internalPermissionsEnable` in `server/mods/paradigm/configs/main.json` must remain `false` so Paradigm resolves permissions and `{prefix}` / `{suffix}` metadata from LuckPerms rather than its internal SQLite `paradigm.db`.
- **Base Player Permissions on `group.default`:** Because `internalPermissionsEnable` is `false`, `group.default` in LuckPerms (inherited by all players and `moderator`) must retain the 19 default Paradigm player nodes (`paradigm.msg`, `paradigm.reply`, `paradigm.mention.player`, `paradigm.spawn`, `paradigm.seen`, `paradigm.ignore`, `paradigm.home`, `paradigm.sethome`, `paradigm.delhome`, `paradigm.homes`, `paradigm.back`, `paradigm.tpa`, `paradigm.tpahere`, `paradigm.tpaccept`, `paradigm.tpdeny`, `paradigm.tpcancel`, `paradigm.warp`, `paradigm.warps`, and `paradigm.warp.info`).
- **Uniform Prefix, Name & Suffix Coloring:** LuckPerms staff prefixes must end with an active trailing color code and no trailing `&r` (`&c&l[OWN] `, `&c[ADM] `, `&d[MOD] `) so Paradigm's `{prefix}{player_name}{suffix}` format in `server/mods/paradigm/configs/chat.json` and `server/mods/paradigm/configs/tablist.json` colors the prefix, nickname, and clan suffix uniformly.
- **Clan Suffix Reservation:** FCM Clans manages user suffixes at priority `100` (`lp user <uuid> meta setsuffix 100 "<tag>"`). Never overwrite or clear user suffixes when modifying roles or permissions.
