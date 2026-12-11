# End's Delight — Configuration Rules (`server/mods/ends_delight/`)

## 1. Configuration Scope (`server/mods/ends_delight/configs/`)
- The only managed configuration file is `server/mods/ends_delight/configs/config/ends_delight-common.toml` — Forge common configuration for Dragon Tooth Knife bonus-damage targets and Enderman Gristle teleport behaviour.
- For the full key reference, defaults, and tuning notes, activate the [`ends-delight-config` skill](./.agents/skills/ends-delight-config/SKILL.md).

## 2. Server Invariants
1. **Exact Structure & Key Set:**
   - The file contains exactly one table, whose quoted name must be kept verbatim: `["Configs for End's Delight"]` (including the apostrophe and spacing). No top-level keys and no other tables.
   - The table contains exactly four keys, `allowedMobs`, `enableGristleTeleport`, `teleportRangeSize`, and `teleportMaxHeight` — no extra, renamed, or missing keys.
2. **Strict Types & Ranges:**
   - `allowedMobs`: array of strings; every entry must be a lowercase `namespace:path` entity id (for example `"minecraft:enderman"`). Entity tags (`#...`) are **not** supported. An empty array `[]` is allowed and disables the bonus damage.
   - `enableGristleTeleport`: TOML boolean (`true` / `false`), default `true`.
   - `teleportRangeSize`: integer `1 ~ 32` (default `24`) — height of the vertical window for the teleport's starting Y.
   - `teleportMaxHeight`: integer `1 ~ 64` (default `32`) — top of that window, in blocks above the player.
   - Neither key changes the horizontal teleport offset, which is fixed at up to ±4 blocks.
   - Integers must not be written as floats or strings.
3. **Restart Discipline:**
   - `ends_delight-common.toml` is read at startup and is not live-reloadable via RCON; restart the server after changes.
   - This is a common config and is server-authoritative: bonus damage and teleport behaviour are decided by the server, so no matching client-side config is required.

## 3. Sanitized & Excluded Files
- Never place runtime, world, player, log, or mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`, or any `world/`, `logs/`, `mods/` entry) inside `server/mods/ends_delight/configs/`.
- Never place binary, archive, database, log, or temporary artifacts (`*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock`) or symlinks inside `server/mods/ends_delight/configs/`.
- This mod has no credentials, tokens, passwords, API keys, or webhook URLs, and none may be added to `server/mods/ends_delight/configs/`.
- Do not add extra files to `server/mods/ends_delight/configs/`; the only managed file is `config/ends_delight-common.toml`.
