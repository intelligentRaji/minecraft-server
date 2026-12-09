"""Pydantic v2 validation schemas for Biomes O' Plenty static configs."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import StrictModConfigModel

BIOME_TOGGLES_REL_PATH = "config/biomesoplenty/biome_toggles.json"
GAMEPLAY_REL_PATH = "config/biomesoplenty/gameplay.toml"
GENERATION_REL_PATH = "config/biomesoplenty/generation.toml"

NonNegativeWeight = Annotated[int, Field(ge=0)]


class BiomeTogglesConfig(StrictModConfigModel):
    """Exact 66-key flat boolean map for `config/biomesoplenty/biome_toggles.json`."""

    aspen_glade_enabled: bool
    auroral_garden_enabled: bool
    bayou_enabled: bool
    bog_enabled: bool
    cold_desert_enabled: bool
    coniferous_forest_enabled: bool
    crag_enabled: bool
    crystalline_chasm_enabled: bool
    dead_forest_enabled: bool
    dryland_enabled: bool
    dune_beach_enabled: bool
    erupting_inferno_enabled: bool
    field_enabled: bool
    fir_clearing_enabled: bool
    floodplain_enabled: bool
    forested_field_enabled: bool
    fungal_jungle_enabled: bool
    glowing_grotto_enabled: bool
    grassland_enabled: bool
    gravel_beach_enabled: bool
    highland_enabled: bool
    hot_springs_enabled: bool
    jacaranda_glade_enabled: bool
    jade_cliffs_enabled: bool
    lavender_field_enabled: bool
    lush_desert_enabled: bool
    lush_savanna_enabled: bool
    maple_woods_enabled: bool
    marsh_enabled: bool
    mediterranean_forest_enabled: bool
    moor_enabled: bool
    muskeg_enabled: bool
    mystic_grove_enabled: bool
    old_growth_dead_forest_enabled: bool
    old_growth_woodland_enabled: bool
    ominous_woods_enabled: bool
    orchard_enabled: bool
    origin_valley_enabled: bool
    overgrown_greens_enabled: bool
    pasture_enabled: bool
    prairie_enabled: bool
    pumpkin_patch_enabled: bool
    rainforest_enabled: bool
    redwood_forest_enabled: bool
    rocky_rainforest_enabled: bool
    rocky_shrubland_enabled: bool
    scrubland_enabled: bool
    seasonal_forest_enabled: bool
    shrubland_enabled: bool
    snowblossom_grove_enabled: bool
    snowy_coniferous_forest_enabled: bool
    snowy_fir_clearing_enabled: bool
    snowy_maple_woods_enabled: bool
    spider_nest_enabled: bool
    tropics_enabled: bool
    tundra_enabled: bool
    undergrowth_enabled: bool
    visceral_heap_enabled: bool
    volcanic_plains_enabled: bool
    volcano_enabled: bool
    wasteland_enabled: bool
    wasteland_steppe_enabled: bool
    wetland_enabled: bool
    wintry_origin_valley_enabled: bool
    withered_abyss_enabled: bool
    woodland_enabled: bool


class GameplayGeneralSection(StrictModConfigModel):
    """`[general]` table in `config/biomesoplenty/gameplay.toml`."""

    wandering_trader_trades: bool


class GameplayConfig(StrictModConfigModel):
    """Top-level schema for `config/biomesoplenty/gameplay.toml`."""

    general: GameplayGeneralSection


class NetherGenerationSection(StrictModConfigModel):
    """`[nether]` table in `config/biomesoplenty/generation.toml`."""

    bop_nether_region_weight: NonNegativeWeight
    bop_nether_rare_region_weight: NonNegativeWeight


class OverworldGenerationSection(StrictModConfigModel):
    """`[overworld]` table in `config/biomesoplenty/generation.toml`."""

    bop_primary_overworld_region_weight: NonNegativeWeight
    bop_overworld_rare_region_weight: NonNegativeWeight
    bop_secondary_overworld_region_weight: NonNegativeWeight


class GenerationConfig(StrictModConfigModel):
    """Top-level schema for `config/biomesoplenty/generation.toml`."""

    nether: NetherGenerationSection
    overworld: OverworldGenerationSection
