"""Pydantic v2 validation schemas for Dynamic Trees (`dynamictrees-*.toml`)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

COMMON_REL_PATH = "config/dynamictrees-common.toml"
SERVER_REL_PATH = "world/serverconfig/dynamictrees-server.toml"

SwampOaksMode = Literal["ROOTED", "SUNK", "DISABLED"]
AxeDamageMode = Literal["VANILLA", "THICKNESS", "VOLUME"]


class CommonVanillaSection(StrictModConfigModel):
    """`[vanilla]` table in `dynamictrees-common.toml`."""

    replaceVanillaSapling: bool
    replaceNyliumFungi: bool
    cancelVanillaVillageTrees: bool


class CommonMiscSection(StrictModConfigModel):
    """`[misc]` table in `dynamictrees-common.toml`."""

    generateDirtBucketRecipes: bool
    generateMegaSeedRecipe: bool
    biocharBrewingBase: NonEmptyStr


class CommonIntegrationSection(StrictModConfigModel):
    """`[integration]` table in `dynamictrees-common.toml`."""

    preferredSeasonMod: NonEmptyStr
    enableSeasonalSeedDropFactor: bool
    enableSeasonalGrowthFactor: bool
    enableSeasonalFruitProductionFactor: bool


class DynamicTreesCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/dynamictrees-common.toml`."""

    vanilla: CommonVanillaSection
    misc: CommonMiscSection
    integration: CommonIntegrationSection


class ServerSeedsSection(StrictModConfigModel):
    """`[seeds]` table in `dynamictrees-server.toml`."""

    leavesSeedDropRate: FiniteNumber = Field(ge=0.0, le=64.0)
    voluntarySeedDropRate: FiniteNumber = Field(ge=0.0, le=1.0)
    seedPlantRate: FiniteNumber = Field(ge=0.0, le=1.0)
    timeToLive: int = Field(ge=0, le=6000)
    seedOnlyForest: bool
    seedMinForestness: FiniteNumber = Field(ge=0.0, le=1.0)


class ServerTreesSection(StrictModConfigModel):
    """`[trees]` table in `dynamictrees-server.toml`."""

    growthMultiplier: FiniteNumber = Field(ge=0.0, le=16.0)
    harvestMultiplier: FiniteNumber = Field(ge=0.0, le=128.0)
    maxTreeHardness: FiniteNumber = Field(ge=1.0, le=200.0)
    treeHardnessMultiplier: FiniteNumber = Field(ge=0.0078125, le=32.0)
    growthFolding: int = Field(ge=1, le=8)
    dropSticks: bool
    scaleBiomeGrowthRate: FiniteNumber = Field(ge=0.0, le=1.0)
    diseaseChance: FiniteNumber = Field(ge=0.0, le=1.0)
    maxBranchRotRadius: int = Field(ge=0, le=24)
    rootyBlockHardnessMultiplier: FiniteNumber = Field(ge=0.0, le=128.0)
    swampOaksInWater: SwampOaksMode
    boneMealGrowthPulses: int = Field(ge=1, le=512)


class ServerInteractionSection(StrictModConfigModel):
    """`[interaction]` table in `dynamictrees-server.toml`."""

    isLeavesPassable: bool
    vanillaLeavesCollision: bool
    enableBranchClimbling: bool
    canopyCrash: bool
    axeDamageMode: AxeDamageMode
    enableFallingTrees: bool
    enableFallingTreeDamage: bool
    fallingTreeDamageMultiplier: FiniteNumber = Field(ge=0.0, le=100.0)
    dirtBucketPlacesDirt: bool
    sloppyBreakDrops: bool
    minRadiusForStrip: int = Field(ge=0, le=24)
    enableStripRadiusReduction: bool
    canBoneMealFruit: bool
    canBoneMealPods: bool
    dynamicSaplingDrops: bool


class ServerWorldSection(StrictModConfigModel):
    """`[world]` table in `dynamictrees-server.toml`."""

    podzolGen: bool
    worldGen: bool
    dimensionsBlacklist: list[NonEmptyStr]


class ServerDebugSection(StrictModConfigModel):
    """`[debug]` table in `dynamictrees-server.toml`."""

    debug: bool


class DynamicTreesServerConfig(StrictModConfigModel):
    """Top-level schema for `world/serverconfig/dynamictrees-server.toml`."""

    growthFolding: int = Field(ge=0, le=4096)
    seeds: ServerSeedsSection
    trees: ServerTreesSection
    interaction: ServerInteractionSection
    world: ServerWorldSection
    debug: ServerDebugSection
