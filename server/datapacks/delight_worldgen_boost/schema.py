"""Pydantic v2 validation schemas for the `delight_worldgen_boost` datapack.

Custom values (each is pinned, so an accidental edit fails validation):

- Avocado biomes: default 3 vanilla jungles; ours adds 5 Biomes O' Plenty ones,
  because that is where players mostly are.
- Avocado frequency: 1 in 10 chunks, same as the mod default. Every chunk was too many.
- Avocado heightmap: default OCEAN_FLOOR; ours MOTION_BLOCKING_NO_LEAVES, because dense
  canopies put the tree on top of leaves, where it fails.
- Coffee: default 1 attempt in 1 of 25 chunks; ours 40 in every chunk, because the
  generator only searches near one random height, so most attempts fail.
- Dynamic Trees exclusion: default none; ours lists avocado, because Dynamic Trees
  removes every `minecraft:tree` feature.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AVOCADO_BIOMES_REL = "data/culturaldelights/forge/biome_modifier/trees_avocado.json"
AVOCADO_PLACEMENT_REL = "data/culturaldelights/worldgen/placed_feature/trees_avocado.json"
COFFEE_PLACEMENT_REL = "data/farmersrespite/worldgen/placed_feature/patch_wild_coffee_bush.json"
EXCLUSIONS_REL = "data/dynamictrees/tags/worldgen/placed_feature/feature_canceller_exclusions.json"

AVOCADO_BIOMES: tuple[str, ...] = (
    "minecraft:bamboo_jungle",
    "minecraft:sparse_jungle",
    "minecraft:jungle",
    "biomesoplenty:floodplain",
    "biomesoplenty:fungal_jungle",
    "biomesoplenty:rainforest",
    "biomesoplenty:rocky_rainforest",
    "biomesoplenty:tropics",
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class BiomeList(_Strict):
    type: Literal["forge:or"]
    values: list[str]

    @field_validator("values")
    @classmethod
    def _pinned_biomes(cls, values: list[str]) -> list[str]:
        if tuple(values) != AVOCADO_BIOMES:
            raise ValueError(f"custom value: avocado biomes must be {list(AVOCADO_BIOMES)} (see schema.py docstring)")
        return values


class AvocadoBiomeModifier(_Strict):
    type: Literal["forge:add_features"]
    biomes: BiomeList
    features: Literal["culturaldelights:trees_avocado"]
    step: Literal["vegetal_decoration"]


class AvocadoRarity(_Strict):
    type: Literal["minecraft:rarity_filter"]
    chance: Literal[10]


class CoffeeCount(_Strict):
    type: Literal["minecraft:count"]
    count: Literal[40]


class InSquare(_Strict):
    type: Literal["minecraft:in_square"]


class WaterDepth(_Strict):
    type: Literal["minecraft:surface_water_depth_filter"]
    max_water_depth: Literal[0]


class Heightmap(_Strict):
    type: Literal["minecraft:heightmap"]
    heightmap: Literal["MOTION_BLOCKING_NO_LEAVES"]


class BiomeFilter(_Strict):
    type: Literal["minecraft:biome"]


class BelowTop(_Strict):
    below_top: Literal[0]


class AboveBottom(_Strict):
    above_bottom: Literal[0]


class UniformHeight(_Strict):
    type: Literal["minecraft:uniform"]
    max_inclusive: BelowTop
    min_inclusive: AboveBottom


class HeightRange(_Strict):
    type: Literal["minecraft:height_range"]
    height: UniformHeight


class AvocadoPlacedFeature(_Strict):
    feature: Literal["culturaldelights:avocado_spawn"]
    placement: tuple[AvocadoRarity, InSquare, WaterDepth, Heightmap, BiomeFilter] = Field(strict=False)


class CoffeePlacedFeature(_Strict):
    feature: Literal["farmersrespite:patch_wild_coffee_bush"]
    placement: tuple[CoffeeCount, InSquare, HeightRange, BiomeFilter] = Field(strict=False)


class CancellerExclusionTag(_Strict):
    """Placed features Dynamic Trees must not remove."""

    replace: Literal[False]
    values: list[Literal["culturaldelights:trees_avocado"]] = Field(min_length=1, max_length=1)
