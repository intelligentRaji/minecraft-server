# Delight Worldgen Boost — Datapack Rules (`server/datapacks/delight_worldgen_boost/`)

## 1. Configuration Scope
- Edit this static (`mode = "static"`) datapack directly inside `server/datapacks/delight_worldgen_boost/`:
  - `manifest.toml`: metadata (`pack_format = 15`, `required_mods = ["biomesoplenty", "culturaldelights", "farmersrespite"]`, `reload_scope = "restart_new_chunks"`).
  - `pack/pack.mcmeta`: Minecraft 1.20.1 pack descriptor.
  - `pack/data/culturaldelights/forge/biome_modifier/trees_avocado.json`: biomes with avocado trees.
  - `pack/data/culturaldelights/worldgen/placed_feature/trees_avocado.json`: avocado frequency and placement.
  - `pack/data/farmersrespite/worldgen/placed_feature/patch_wild_coffee_bush.json`: wild coffee frequency.
  - `pack/data/dynamictrees/tags/worldgen/placed_feature/feature_canceller_exclusions.json`: keeps Dynamic Trees from removing avocado trees.
- For background and tuning guidance, activate the [`delight-worldgen-boost-datapack` skill](.agents/skills/delight-worldgen-boost-datapack/SKILL.md).

## 2. Server Invariants
1. Avocado biomes are the three vanilla jungles plus `floodplain`, `fungal_jungle`, `rainforest`, `rocky_rainforest` and `tropics` from Biomes O' Plenty.
2. Avocado: `rarity_filter` chance `10` (1 in 10 chunks), heightmap `MOTION_BLOCKING_NO_LEAVES`.
3. Coffee: `count = 40` attempts per chunk, no rarity filter.
4. The exclusion tag keeps `"replace": false` and lists `culturaldelights:trees_avocado`.
5. These values are pinned. To change one, update `schema.py` (including its table of mod defaults) together with the JSON.
6. Changes need a server restart and only affect newly generated chunks.

## 3. Excluded Files
- Never edit `deploy/local/data/world/datapacks/delight_worldgen_boost/` or `deploy/prod/data/world/datapacks/delight_worldgen_boost/` directly.
- Never place runtime or world state (`world/`, `logs/`, `mods/`, `config/`, `datapacks/`), symlinks, secrets, or archive/binary artifacts (`*.zip`, `*.jar`, `*.db`, `*.log`, `*.tmp`, `*.lock`) inside this folder.
