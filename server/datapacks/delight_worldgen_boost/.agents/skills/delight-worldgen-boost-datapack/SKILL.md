---
name: delight-worldgen-boost-datapack
description: Tune how often avocado trees (Cultural Delights) and wild coffee bushes (Farmer's Respite) generate, and which biomes get avocado. Use when avocado or coffee is missing, too rare or too common.
---

# Delight Worldgen Boost

Files live under `server/datapacks/delight_worldgen_boost/pack/data/`. Rules and pinned values: [AGENTS.md](../../../AGENTS.md).

## Why the defaults fail on this modpack
- **Avocado:** Dynamic Trees removes any feature of type `minecraft:tree` from overworld biomes, whichever mod added it. Listing the placed feature in the `dynamictrees:feature_canceller_exclusions` tag keeps it.
- **Avocado in dense jungles:** with the `OCEAN_FLOOR` heightmap the spawn point lands on leaves and the sapling check fails. `MOTION_BLOCKING_NO_LEAVES` looks below the canopy.
- **Coffee:** only generates in `minecraft:basalt_deltas`. The generator searches a few blocks around one random height, so most attempts hit solid rock or open air; the default 1-in-25 rarity on top makes it practically absent.

## Tuning
| Want | Change |
|---|---|
| More or fewer avocado trees | Lower or raise `chance` in the avocado `minecraft:rarity_filter` (currently 1 in 10 chunks) |
| Avocado in another biome | Add its ID to `biomes.values` in the biome modifier |
| Less or more coffee | Lower or raise `count` in the coffee placed feature |

Measured over 625 freshly generated chunks per area: at one avocado attempt per chunk, trees in 24 chunks around a sparse jungle and 26 around a Biomes O' Plenty rainforest (expect about a tenth of that now); coffee bushes in about 100 chunks around basalt deltas.

## Applying changes
Restart the server. Only chunks generated afterwards are affected; explore new land to see the result.
