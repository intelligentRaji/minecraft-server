# Farmer's Respite — Configuration Rules (`server/mods/farmersrespite/`)

## 1. Configuration Scope (`server/mods/farmersrespite/configs/`)
- The only managed configuration file is `server/mods/farmersrespite/configs/config/farmersrespite-common.toml` — Forge common configuration controlling whether tea bushes and coffee bushes accept bone meal.
- For the full key reference, defaults, and tuning notes, activate the [`farmersrespite-config` skill](./.agents/skills/farmersrespite-config/SKILL.md).

## 2. Server Invariants
1. **Exact Structure & Key Set:**
   - The file contains exactly one table, `[settings]`, and no top-level keys.
   - `[settings]` contains exactly two keys, `enableBoneMealTeaBush` and `enableBoneMealCoffeeBush` — no extra, renamed, or missing keys.
2. **Strict Types:**
   - Both keys must be TOML booleans (`true` / `false`), never quoted strings or integers. Both default to `false`.
3. **Restart Discipline:**
   - `farmersrespite-common.toml` is read at startup and is not live-reloadable via RCON; restart the server after changes.
   - This is a common config and is server-authoritative: bone-meal behaviour is decided by the server, so no matching client-side config is required.

## 3. Sanitized & Excluded Files
- Never place runtime, world, player, log, or mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`, or any `world/`, `logs/`, `mods/` entry) inside `server/mods/farmersrespite/configs/`.
- Never place binary, archive, database, log, or temporary artifacts (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`) or symlinks inside `server/mods/farmersrespite/configs/`.
- This mod has no credentials, tokens, passwords, API keys, or webhook URLs, and none may be added to `server/mods/farmersrespite/configs/`.
- Do not add extra files to `server/mods/farmersrespite/configs/`; the only managed file is `config/farmersrespite-common.toml`.
