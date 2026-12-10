---
name: twilightdelight-config
description: Inspect and configure Twilight's Flavor & Delight common settings (hostile fire/frost/poison food-effect range, the currently unused auroraRange key, and Twilight rich soil growth trials) in server/mods/twilightdelight/configs/config/twilightdelight-common.toml.
---

# Twilight's Flavor & Delight Configuration Guide (`twilightdelight-config`)

Use this skill to inspect and modify **Twilight's Flavor & Delight** (`modpack/server-client/twilightdelight-2.2.10.jar`) configuration in `server/mods/twilightdelight/configs/`. The mod is a Farmer's Delight addon for the Twilight Forest.

> **Startup Forge TOML Config:** `config/twilightdelight-common.toml` is not live-reloadable via RCON; restart the server after changes. It is a common config and is server-authoritative, so no client-side copy needs to match.

---

## 1. Configuration File Overview (`server/mods/twilightdelight/configs/`)

| File | Scope & Purpose | Format |
| :--- | :--- | :--- |
| `config/twilightdelight-common.toml` | Forge common settings: range of hostile fire/frost/poison food effects, `auroraRange` (accepted but currently unused), and Twilight rich soil/farmland growth boosts per random tick. | TOML (top-level keys, no tables) |

---

## 2. `config/twilightdelight-common.toml` Reference

All keys are **top-level**; the file has no `[...]` tables. It contains exactly these three integer keys:

- `effectRange` (integer `0 ~ 128`, default `6`): How far the mod's hostile food effects (such as fire, frost, and poison) reach. This is not a spherical radius: the server takes the hitbox of any living entity that has the effect, grows that box by `effectRange` blocks in every direction, and affects hostile (enemy) mobs inside the box. The search runs server-side every 10 ticks (twice per second). With `0` the box is just the holder's own hitbox, so hostile mobs overlapping it are still affected; `0` nearly, but not fully, disables the reach. The client also reads this value to draw the effect's particle ring, so a mismatched client config only changes visuals; gameplay is decided by the server.
- `auroraRange` (integer `0 ~ 128`, default `24`): Accepted and validated, but not read by any gameplay code in this mod version (`2.2.10`); changing it currently has no gameplay or performance effect.
- `richSoilTrials` (integer `0 ~ 32`, default `5`): Number of growth-boost trials Twilight rich soil/farmland makes per random tick for the plants above and below it. Each trial is still gated by Farmer's Delight's `richSoilBoostChance` (see `server/mods/farmersdelight/configs/config/farmersdelight-common.toml`), so more trials mean more chances, not guaranteed growth. `0` disables the boost.

Example (defaults):

```toml
effectRange = 6
auroraRange = 24
richSoilTrials = 5
```

---

## 3. Tuning Guidance
- **`effectRange`:** The default `6` keeps the effect close to the entity holding it. Keep it modest: a larger box covers more mobs (a stronger area effect) and makes each twice-per-second search a little more expensive when many entities have the effect. Use `0` to limit the effect to mobs touching the holder's hitbox.
- **`auroraRange`:** Leave at the default `24`; it currently has no effect.
- **`richSoilTrials`:** Raise moderately (for example `8`–`10`) for faster farming on Twilight rich soil. Because each trial is gated by `richSoilBoostChance` (default `0.2` in Farmer's Delight), the default `5` trials give roughly one boost per random tick on average; higher values scale that up. Set `0` to disable the soil's growth boost.

---

## 4. Mandatory Invariants

1. **Exact Structure, Key Set & Types:**
   - Keep all keys top-level (no tables) and keep exactly `effectRange`, `auroraRange`, and `richSoilTrials`; do not add, rename, or remove keys.
   - Values must be TOML integers (never floats or strings): `effectRange` `0 ~ 128`, `auroraRange` `0 ~ 128`, `richSoilTrials` `0 ~ 32`.
2. **Restart Discipline:**
   - Restart the server after any change; the file is not live-reloadable via RCON.
   - The common config is server-authoritative; no client config changes are needed.
3. **Excluded Runtime State & Secrets:**
   - Never place world/player/log/mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`), `*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock` files, or symlinks inside `server/mods/twilightdelight/configs/`.
   - This mod has no credentials, tokens, or webhook URLs; never add any.
