---
name: farmersrespite-config
description: Inspect and configure Farmer's Respite common settings (bone meal toggles for tea bushes and coffee bushes) in server/mods/farmersrespite/configs/config/farmersrespite-common.toml.
---

# Farmer's Respite Configuration Guide (`farmersrespite-config`)

Use this skill to inspect and modify **Farmer's Respite** (`modpack/server-client/farmersrespite-1.20.1-2.1.2.jar`) configuration in `server/mods/farmersrespite/configs/`. Farmer's Respite is a Farmer's Delight addon that adds tea and coffee bushes and their drinks.

> **Startup Forge TOML Config:** `config/farmersrespite-common.toml` is not live-reloadable via RCON; restart the server after changes. It is a common config and is server-authoritative, so no client-side copy needs to match.

---

## 1. Configuration File Overview (`server/mods/farmersrespite/configs/`)

| File | Scope & Purpose | Format |
| :--- | :--- | :--- |
| `config/farmersrespite-common.toml` | Forge common settings: whether tea bushes and coffee bushes can be grown with bone meal. | TOML |

---

## 2. `config/farmersrespite-common.toml` Reference

The file has a single table, `[settings]` ("Game settings"), with exactly these two keys:

### `[settings]`
- `enableBoneMealTeaBush` (boolean, default `false`): Whether tea bushes are bonemealable.
- `enableBoneMealCoffeeBush` (boolean, default `false`): Whether coffee bushes are bonemealable.

Example (defaults):

```toml
[settings]
	enableBoneMealTeaBush = false
	enableBoneMealCoffeeBush = false
```

---

## 3. Tuning Guidance
- Keep both toggles `false` (default) to preserve the mod's intended slower tea/coffee progression, where bushes grow only naturally.
- Set a toggle to `true` to let players speed up that bush with bone meal; this makes tea or coffee resources easier to farm. Each toggle is independent, so you can enable one crop without the other.

---

## 4. Mandatory Invariants

1. **Exact Structure, Key Set & Types:**
   - Keep exactly one table, `[settings]`, with exactly `enableBoneMealTeaBush` and `enableBoneMealCoffeeBush`; do not add, rename, or remove keys, and do not add top-level keys or other tables.
   - Both values must be TOML booleans (`true` / `false`), never strings or numbers.
2. **Restart Discipline:**
   - Restart the server after any change; the file is not live-reloadable via RCON.
   - The common config is server-authoritative; no client config changes are needed.
3. **Excluded Runtime State & Secrets:**
   - Never place world/player/log/mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`), `*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock` files, or symlinks inside `server/mods/farmersrespite/configs/`.
   - This mod has no credentials, tokens, or webhook URLs; never add any.
