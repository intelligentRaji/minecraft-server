# Twilight Forest Larger Biomes — Datapack Rules (`server/datapacks/tf_larger_biomes/`)

## 1. Configuration Scope (`server/datapacks/tf_larger_biomes/`)
- Edit this static (`mode = "static"`) datapack directly inside `server/datapacks/tf_larger_biomes/`:
  - `manifest.toml` — Datapack metadata (`slug`, `pack_format = 15`, `required_mods = ["twilightforest"]`, `reload_scope = "restart_new_chunks"`).
  - `pack/pack.mcmeta` — Minecraft 1.20.1 pack descriptor (`pack_format = 15`).
  - `pack/data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json` — Raw Twilight Forest biome layer stack JSON validated by Pydantic v2 in `schema.py`.
- For zoom-layer math, landmark spacing trade-offs, and editing guidance, activate the [`tf-larger-biomes-datapack` skill](.agents/skills/tf-larger-biomes-datapack/SKILL.md).

## 2. Server Invariants
1. **Strict Pydantic v2 Schema (`manifest.toml`, `pack/pack.mcmeta`, and `random_forest_biomes.json`):**
   - `manifest.toml` must keep `slug = "tf_larger_biomes"`, `pack_format = 15`, `mode = "static"`, `required_mods = ["twilightforest"]`, and `reload_scope = "restart_new_chunks"`.
   - `random_forest_biomes.json` must preserve all five core Twilight Forest progression layers (`random_biomes`, `key_biomes`, `companion_biomes`, `stabilize`, `border`) with strict lowercase `ResourceLocation` biome IDs and no unknown keys.
2. **Progression-Safe Zoom Bounds (`6..9` Total `twilightforest:zoom` Layers):**
   - Total `twilightforest:zoom` layers must stay within `6..9` (vanilla `6` + `0..3` extra zooms; recommended: `7` total = 2× biome width / 4× area). More than 9 total zoom layers pushes boss biomes tens of thousands of blocks apart and can break progression inside bounded worlds (such as `prod`'s 40,000 × 40,000 worldborder).
3. **Startup / World-Load & New-Chunks Discipline (`restart_new_chunks`):**
   - Biome layer stack overrides are loaded at world-load and are **not** live-reloadable via `/reload`. Changes require a server restart and apply **only to newly generated Twilight Forest chunks** (existing chunks retain their original biomes unless the dimension is reset).

## 3. Excluded Files
- Never edit `deploy/local/data/world/datapacks/tf_larger_biomes/` or `deploy/prod/data/world/datapacks/tf_larger_biomes/` directly.
- Never place runtime or world state (`world/`, `logs/`, `mods/`, `config/`, `datapacks/`), symlinks, secrets, or archive/binary artifacts (`*.zip`, `*.jar`, `*.db`, `*.log`, `*.tmp`, `*.lock`) inside `server/datapacks/tf_larger_biomes/`.
