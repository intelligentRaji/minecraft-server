---
trigger: always_on
description: Declarative invariants for Minecraft server operations, permissions, and chat formatting
---

# Minecraft Server Operations & Plugin Architecture

### Zero-Downtime & Restart Discipline
- **Live Changes First:** Never restart or stop `mc-forge-server` (`prod`) or `mc-forge-dev` (`dev`) for live-capable changes (LuckPerms groups/permissions, scoreboard teams, `op`/`deop`, gamerules, or whitelist updates).
- **When Restarts Are Valid:** Only restart `mc` when server mods (`deploy/dev/modpack/` or `deploy/prod/modpack/` `server-only/` / `server-client/` synced to `data/mods/`) or startup-only configs (`server.properties`, `deploy/dev/docker-compose.yml`, `deploy/prod/docker-compose.prod.yml`, non-reloadable mod configs) change.
- **Core `server.properties` Source of Truth:** Edit `server.properties` keys via environment variables in `deploy/dev/docker-compose.yml` / `deploy/dev/.env` (dev) or `deploy/prod/docker-compose.prod.yml` (prod; user-managed `deploy/prod/.env`). `itzg/minecraft-server` regenerates `server.properties` on startup—never edit `deploy/dev/data/server.properties` or `deploy/prod/data/server.properties` directly.

### Production Isolation & Secret Guardrails
- **Never Edit `deploy/prod/` Directly:** Production runtime files (`deploy/prod/runtime/`), modpack jars (`deploy/prod/modpack/`), and state (`deploy/prod/data/`) are managed solely via `python3 -m ci sync-prod` / `make prod-*` targets.
- **Never Read `.env` Secret Files:** Do not inspect or read `deploy/prod/.env`, `deploy/dev/.env`, or `.env` secret values.

### Environment-Scoped Restarts & Disruptive Action Guardrails
- **Dev (`mc-forge-dev`) Autonomous Restarts Allowed:** Agents may autonomously run `make dev-up`, `make dev-restart`, `make dev-reload`, `make dev-logs`, and `make dev-status` on `dev` (`mc-forge-dev`) when validating mod or configuration changes.
- **Prod (`mc-forge-server`) Explicit Confirmation:** Obtain user confirmation before running `stop`, `kick`, `ban`, `whitelist off`, or restarting/stopping/updating `mc-forge-server` (`make prod-restart`, `make prod-down`, `make prod-update`).
- **Prod Pre-Check:** When players may be online on `prod`, check `list` and run `save-all` via `minecraft-rcon` (`--env prod`) before any planned container restart or update.

### Skill & Script Decoupling
- **Single-Domain Scripts:** Keep each skill's scripts focused strictly on its own domain (e.g., data lookup or single-purpose execution).
- **Skill Handoffs Over Imports:** Never import Python functions across different skills; skills must hand off to one another by activating the target skill (e.g., `minecraft-role-manager` $\rightarrow$ `minecraft-rcon`).

### Permissions, Chat & Clan Tag Invariants
- **LuckPerms as Single Source of Truth:** `internalPermissionsEnable` in `server/mods/paradigm/configs/main.json` must remain `false` so Paradigm resolves permissions and `{prefix}` / `{suffix}` metadata from LuckPerms rather than its internal SQLite `paradigm.db`.
- **Base Player Permissions on `group.default`:** Because `internalPermissionsEnable` is `false`, `group.default` in LuckPerms (inherited by all players and `moderator`) must retain the 19 default Paradigm player nodes (`paradigm.msg`, `paradigm.reply`, `paradigm.mention.player`, `paradigm.spawn`, `paradigm.seen`, `paradigm.ignore`, `paradigm.home`, `paradigm.sethome`, `paradigm.delhome`, `paradigm.homes`, `paradigm.back`, `paradigm.tpa`, `paradigm.tpahere`, `paradigm.tpaccept`, `paradigm.tpdeny`, `paradigm.tpcancel`, `paradigm.warp`, `paradigm.warps`, and `paradigm.warp.info`).
- **Uniform Prefix, Name & Suffix Coloring:** LuckPerms staff prefixes must end with an active trailing color code and no trailing `&r` (`&c&l[OWN] `, `&c[ADM] `, `&d[MOD] `) so Paradigm's `{prefix}{player_name}{suffix}` format in `server/mods/paradigm/configs/chat.json` and `server/mods/paradigm/configs/tablist.json` colors the prefix, nickname, and clan suffix uniformly.
- **Clan Suffix Reservation:** FCM Clans manages user suffixes at priority `100` (`lp user <uuid> meta setsuffix 100 "<tag>"`). Never overwrite or clear user suffixes when modifying roles or permissions.
