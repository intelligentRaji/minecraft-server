# Twilight's Flavor & Delight — Configuration Rules (`server/mods/twilightdelight/`)

## 1. Configuration Scope (`server/mods/twilightdelight/configs/`)
- The only managed configuration file is `server/mods/twilightdelight/configs/config/twilightdelight-common.toml` — Forge common configuration for the hostile food-effect range, the `auroraRange` key (accepted but currently unused by the mod), and Twilight rich soil/farmland growth trials.
- For the full key reference, defaults, and tuning notes, activate the [`twilightdelight-config` skill](./.agents/skills/twilightdelight-config/SKILL.md).

## 2. Server Invariants
1. **Exact Structure & Key Set:**
   - All keys are top-level; the file has **no** TOML tables/sections. Do not wrap keys in a `[...]` table.
   - The file contains exactly three keys, `effectRange`, `auroraRange`, and `richSoilTrials` — no extra, renamed, or missing keys.
2. **Strict Types & Ranges:**
   - All three values must be TOML integers (never floats like `6.0` or quoted strings).
   - `effectRange`: `0 ~ 128` (default `6`).
   - `auroraRange`: `0 ~ 128` (default `24`).
   - `richSoilTrials`: `0 ~ 32` (default `5`).
3. **Restart Discipline:**
   - `twilightdelight-common.toml` is read at startup and is not live-reloadable via RCON; restart the server after changes.
   - This is a common config and is server-authoritative: effect ranges and soil growth are computed by the server, so no matching client-side config is required.
4. **Operational Notes (guidance, not hard rules):**
   - Keep `effectRange` modest: it grows the effect holder's hitbox by that many blocks for a server-side hostile-mob search every 10 ticks, so large values widen the area effect and add some CPU cost.
   - `auroraRange` is validated but not read by gameplay code in mod version `2.2.10`; changing it currently has no effect.

## 3. Sanitized & Excluded Files
- Never place runtime, world, player, log, or mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`, or any `world/`, `logs/`, `mods/` entry) inside `server/mods/twilightdelight/configs/`.
- Never place binary, archive, database, log, or temporary artifacts (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`) or symlinks inside `server/mods/twilightdelight/configs/`.
- This mod has no credentials, tokens, passwords, API keys, or webhook URLs, and none may be added to `server/mods/twilightdelight/configs/`.
- Do not add extra files to `server/mods/twilightdelight/configs/`; the only managed file is `config/twilightdelight-common.toml`.
