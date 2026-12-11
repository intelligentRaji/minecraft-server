# Farmer's Respite Kettle Fix — Datapack Rules (`server/datapacks/farmersrespite_kettle_fix/`)

## 1. Configuration Scope
- Edit this static (`mode = "static"`) datapack directly inside `server/datapacks/farmersrespite_kettle_fix/`:
  - `manifest.toml`: metadata (`pack_format = 15`, `required_mods = ["farmersrespite"]`, `reload_scope = "reload"`).
  - `pack/pack.mcmeta`: Minecraft 1.20.1 pack descriptor.
  - `pack/data/farmersrespite/loot_tables/blocks/kettle.json`: replacement kettle loot table.
- For background and editing guidance, activate the [`farmersrespite-kettle-fix-datapack` skill](.agents/skills/farmersrespite-kettle-fix-datapack/SKILL.md).

## 2. Server Invariants
1. The loot table has exactly one pool with `rolls = 1`, dropping `farmersrespite:kettle`, with the `minecraft:survives_explosion` condition.
2. The only item function is `minecraft:copy_name` from `block_entity`. Do not add `farmersrespite:copy_meal`: it fails to parse and makes the whole table load as empty.
3. No unknown keys are allowed.
4. Changes are picked up by `/reload`.

## 3. Excluded Files
- Never edit `deploy/local/data/world/datapacks/farmersrespite_kettle_fix/` or `deploy/prod/data/world/datapacks/farmersrespite_kettle_fix/` directly.
- Never place runtime or world state (`world/`, `logs/`, `mods/`, `config/`, `datapacks/`), symlinks, secrets, or archive/binary artifacts (`*.zip`, `*.jar`, `*.db`, `*.log`, `*.tmp`, `*.lock`) inside this folder.
