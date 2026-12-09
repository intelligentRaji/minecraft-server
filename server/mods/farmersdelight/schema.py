"""Pydantic v2 validation schema for `config/farmersdelight-common.toml`."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from _bridge import FiniteNumber, ResourceLocation, StrictModConfigModel

TARGET_REL_PATH = "config/farmersdelight-common.toml"

UnitFloat = Annotated[FiniteNumber, Field(ge=0.0, le=1.0)]

MinecraftDyeColor = Literal[
    "white",
    "orange",
    "magenta",
    "light_blue",
    "yellow",
    "lime",
    "pink",
    "gray",
    "light_gray",
    "cyan",
    "purple",
    "blue",
    "brown",
    "green",
    "red",
    "black",
]


class SettingsSection(StrictModConfigModel):
    """`[settings]` table in `farmersdelight-common.toml`."""

    enableFarmerFDTrades: bool
    enableWanderingTraderFDTrades: bool
    enableRopeReeling: bool
    canvasSignDarkBackgroundList: list[MinecraftDyeColor]


class FarmingSection(StrictModConfigModel):
    """`[farming]` table in `farmersdelight-common.toml`."""

    richSoilBoostChance: UnitFloat
    enableTomatoVineClimbingTaggedRopes: bool
    defaultTomatoVineRope: ResourceLocation


class CraftingSection(StrictModConfigModel):
    """`[crafting]` table in `farmersdelight-common.toml`."""

    enableCookingPotRecipeBook: bool
    enableVanillaCropCrates: bool
    cuttingBoardFortuneBonus: UnitFloat


class StackSizeSection(StrictModConfigModel):
    """`[overrides.stack_size]` table in `farmersdelight-common.toml`."""

    enableStackableSoupItems: bool
    soupItemList: list[ResourceLocation]


class OverridesSection(StrictModConfigModel):
    """`[overrides]` table in `farmersdelight-common.toml`."""

    enableVanillaSoupExtraEffects: bool
    enableRabbitStewJumpBoost: bool
    enablePumpkinPieSneakToPlace: bool
    enableCuttingBoardDispenserBehavior: bool
    stack_size: StackSizeSection


class WorldSection(StrictModConfigModel):
    """`[world]` table in `farmersdelight-common.toml`."""

    generateFDChestLoot: bool
    generateVillageCompostHeaps: bool
    generateFDCropsOnVillageFarms: bool


class DebugSection(StrictModConfigModel):
    """`[debug]` table in `farmersdelight-common.toml`."""

    enableTomatoRopePermanence: bool


class FarmersDelightCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/farmersdelight-common.toml`."""

    settings: SettingsSection
    farming: FarmingSection
    crafting: CraftingSection
    overrides: OverridesSection
    world: WorldSection
    debug: DebugSection
