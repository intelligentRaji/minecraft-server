---
name: ends_delight-config
description: Inspect and configure End's Delight common settings (Dragon Tooth Knife bonus-damage mob list and Enderman Gristle teleport toggle and vertical teleport window) in server/mods/ends_delight/configs/config/ends_delight-common.toml.
---

# End's Delight Configuration Guide (`ends_delight-config`)

Use this skill to inspect and modify **End's Delight** (`modpack/server-client/ends_delight-2.6.1+forge.1.20.1.jar`) configuration in `server/mods/ends_delight/configs/`. The mod is a Farmer's Delight addon themed around the End.

> **Startup Forge TOML Config:** `config/ends_delight-common.toml` is not live-reloadable via RCON; restart the server after changes. It is a common config and is server-authoritative, so no client-side copy needs to match.

---

## 1. Configuration File Overview (`server/mods/ends_delight/configs/`)

| File | Scope & Purpose | Format |
| :--- | :--- | :--- |
| `config/ends_delight-common.toml` | Forge common settings: mobs that take Dragon Tooth Knife bonus damage, and teleport behaviour after eating Enderman Gristle items. | TOML (single quoted table) |

---

## 2. `config/ends_delight-common.toml` Reference

The file has exactly one table, and its quoted name must be kept verbatim:

```toml
["Configs for End's Delight"]
```

### `["Configs for End's Delight"]`
- `allowedMobs` (array of entity-id strings, default `["minecraft:enderman", "minecraft:endermite", "minecraft:ender_dragon", "minecraft:shulker"]`): Mobs that the Dragon Tooth Knife deals extra damage to when attacking them.
  - Each entry must be a lowercase `namespace:path` entity id (characters `a-z`, `0-9`, `_`, `.`, `-`, and `/` in the path), e.g. `"minecraft:enderman"` or `"<modid>:<entity>"`.
  - Entity tags such as `"#minecraft:raiders"` are **not** supported.
  - An empty list `[]` disables the bonus damage entirely.
  - This rule is stricter than the mod's own check, which silently ignores malformed entries; here a malformed entry is rejected rather than ignored, so typos surface instead of quietly doing nothing.
- `enableGristleTeleport` (boolean, default `true`): Whether the player teleports after consuming an Enderman Gristle item or an Enderman Gristle Stew item.
- `teleportRangeSize` (integer `1 ~ 32`, default `24`): Height (in blocks) of the **vertical** window from which the teleport's starting Y is picked at random.
- `teleportMaxHeight` (integer `1 ~ 64`, default `32`): Top of that vertical window, in blocks above the player's current Y.

**How the gristle teleport picks a destination:**
- The horizontal offset is fixed at up to ±4 blocks on X and Z (random) and is **not** affected by either config key.
- The starting Y is chosen at random from `player Y + teleportMaxHeight - teleportRangeSize + 1` up to `player Y + teleportMaxHeight`. With the defaults (`24` / `32`) that is 9–32 blocks above the player.
- From that point the mod scans downward to solid ground and places the player there, so the player usually lands at a similar ground level within a few blocks of where they ate.
- Some gristle variants only teleport while the player is sneaking.
- Players not in Creative take damage after a successful teleport: 20–30% of their current health (depending on the gristle variant), or **1.5× their current health if they are below 30% of max health**, which is usually fatal.

Example (defaults):

```toml
["Configs for End's Delight"]
	allowedMobs = ["minecraft:enderman", "minecraft:endermite", "minecraft:ender_dragon", "minecraft:shulker"]
	enableGristleTeleport = true
	teleportRangeSize = 24
	teleportMaxHeight = 32
```

---

## 3. Tuning Guidance
- **`allowedMobs`:** Add End-themed mobs from other mods by their exact entity id (check the id in-game with F3 or via `/summon` tab-completion). List each entity individually, since tags are not accepted. Use `[]` to remove the knife's bonus damage.
- **`enableGristleTeleport`:** Set `false` if random teleporting after eating gristle is disruptive (for example in builds, near claimed areas, or because non-Creative players take teleport damage, which can kill a player at low health); the items can still be eaten.
- **`teleportRangeSize` / `teleportMaxHeight`:** These only shape the vertical starting window, not how far sideways the player moves. A low `teleportMaxHeight` keeps the downward scan close to the player's level (useful under low ceilings or in caves, where a high start can land the player on a surface above). Keeping `teleportRangeSize` at or below `teleportMaxHeight` keeps the whole window above the player. Stay within `1 ~ 32` and `1 ~ 64` respectively.

---

## 4. Mandatory Invariants

1. **Exact Structure, Key Set & Types:**
   - Keep exactly one table named `["Configs for End's Delight"]` (verbatim, quoted) with exactly `allowedMobs`, `enableGristleTeleport`, `teleportRangeSize`, and `teleportMaxHeight`; do not add, rename, or remove keys, and do not add top-level keys or other tables.
   - `allowedMobs` entries must be lowercase `namespace:path` entity ids; no `#` tags; `[]` disables the bonus.
   - `enableGristleTeleport` must be a TOML boolean; `teleportRangeSize` an integer `1 ~ 32`; `teleportMaxHeight` an integer `1 ~ 64` (never floats or strings).
2. **Restart Discipline:**
   - Restart the server after any change; the file is not live-reloadable via RCON.
   - The common config is server-authoritative; no client config changes are needed.
3. **Excluded Runtime State & Secrets:**
   - Never place world/player/log/mod state (`data/world/`, `data/world/playerdata/`, `data/logs/`, `data/mods/`), `*.jar`, `*.db`, `*.sqlite`, `*.log`, `*.gz`, `*.zip`, `*.tar`, `*.tgz`, `*.bak`, `*.tmp`, `*.lock` files, or symlinks inside `server/mods/ends_delight/configs/`.
   - This mod has no credentials, tokens, or webhook URLs; never add any.
