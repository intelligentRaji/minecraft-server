---
name: farmersrespite-kettle-fix-datapack
description: Maintain the datapack that makes the Farmer's Respite kettle drop when broken, by replacing its unparseable loot table. Use when editing the kettle's drops or updating Farmer's Respite.
---

# Farmer's Respite Kettle Fix

## Problem
In Farmer's Respite 1.20.1-2.1.2 the kettle loot table uses `farmersrespite:copy_meal`, which the server reports as an unknown type. The table is rejected as a whole.

## Fix
`server/datapacks/farmersrespite_kettle_fix/pack/data/farmersrespite/loot_tables/blocks/kettle.json` replaces that table.

| Behaviour when broken | Result |
| :--- | :--- |
| Kettle item | Dropped |
| Custom name | Kept (`minecraft:copy_name`) |
| Ingredients | Spilled by the block itself, not by the loot table |
| Brewed drink | Lost |

## Keeping the drink
This would need `minecraft:copy_nbt` into `BlockEntityTag` for the stored fluid, cup and drink slot only. Copying the whole `Inventory` would duplicate the ingredients that the block already spills. Test in-game before adopting it.

## Updating the mod
When Farmer's Respite is updated, check whether its own kettle loot table loads without errors. If it does, remove this datapack.

## Reload
Run `/reload` after changing the loot table.
