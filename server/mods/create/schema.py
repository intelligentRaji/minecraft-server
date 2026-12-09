"""Pydantic v2 validation schemas for Create (`create-common.toml`, `create-server.toml`)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field, field_validator

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

COMMON_REL_PATH = "config/create-common.toml"
SERVER_REL_PATH = "world/serverconfig/create-server.toml"

ContraptionMovementMode = Literal["MOVABLE", "NO_PICKUP", "UNMOVABLE"]
DeployerAttackMode = Literal["ALL", "CREEPERS", "NONE"]
BottomlessFluidMode = Literal["ALLOW_ALL", "DENY_ALL", "ALLOW_BY_TAG", "DENY_BY_TAG"]

NonNegFinite = Annotated[FiniteNumber, Field(ge=0.0)]


class WorldgenSection(StrictModConfigModel):
    """`[worldgen]` table in `create-common.toml`."""

    disableWorldGen: bool


class CreateCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/create-common.toml`."""

    worldgen: WorldgenSection


class InfrastructureSection(StrictModConfigModel):
    """`[infrastructure]` table in `create-server.toml`."""

    tickrateSyncTimer: int = Field(ge=6)


class RecipesSection(StrictModConfigModel):
    """`[recipes]` table in `create-server.toml`."""

    bulkPressing: bool
    bulkCutting: bool
    allowBrewingInMixer: bool
    allowShapelessInMixer: bool
    allowShapedSquareInPress: bool
    allowRegularCraftingInCrafter: bool
    maxFireworkIngredientsInCrafter: int = Field(ge=2)
    allowStonecuttingOnSaw: bool
    allowCastingBySpout: bool
    displayLogStrippingRecipes: bool
    lightSourceCountForRefinedRadiance: int = Field(ge=2)
    enableRefinedRadianceRecipe: bool
    enableShadowSteelRecipe: bool


class EncasedFanSection(StrictModConfigModel):
    """`[kinetics.encasedFan]` table in `create-server.toml`."""

    fanPushDistance: int = Field(ge=6)
    fanPullDistance: int = Field(ge=6)
    fanBlockCheckRate: int = Field(ge=11)
    fanRotationArgmax: int = Field(ge=65)
    fanProcessingTime: int = Field(ge=0)


class ContraptionsSection(StrictModConfigModel):
    """`[kinetics.contraptions]` table in `create-server.toml`."""

    maxBlocksMoved: int = Field(ge=2)
    maxChassisRange: int = Field(ge=2)
    maxPistonPoles: int = Field(ge=2)
    maxRopeLength: int = Field(ge=2)
    maxCartCouplingLength: int = Field(ge=2)
    rollerFillDepth: int = Field(ge=2)
    survivalContraptionPickup: bool
    movableSpawners: ContraptionMovementMode
    amethystMovement: ContraptionMovementMode
    movableObsidian: ContraptionMovementMode
    movableReinforcedDeepslate: ContraptionMovementMode
    moveItemsToStorage: bool
    harvestPartiallyGrown: bool
    harvesterReplants: bool
    minecartContraptionInContainers: bool
    stabiliseStableContraptions: bool
    syncPlayerPickupHitboxWithContraptionHitbox: bool
    noDropWhenContraptionReplaceBlocks: bool


class KineticsStatsSection(StrictModConfigModel):
    """`[kinetics.stats]` table in `create-server.toml`."""

    mediumSpeed: FiniteNumber = Field(ge=0.0, le=4096.0)
    fastSpeed: FiniteNumber = Field(ge=0.0, le=65535.0)
    mediumStressImpact: FiniteNumber = Field(ge=0.0, le=4096.0)
    highStressImpact: FiniteNumber = Field(ge=0.0, le=65535.0)
    mediumCapacity: FiniteNumber = Field(ge=0.0, le=4096.0)
    highCapacity: FiniteNumber = Field(ge=0.0, le=65535.0)


class StressValuesV2Section(StrictModConfigModel):
    """`[kinetics.stressValues.v2]` table in `create-server.toml`."""

    impact: dict[NonEmptyStr, NonNegFinite]
    capacity: dict[NonEmptyStr, NonNegFinite]

    @field_validator("impact", "capacity")
    @classmethod
    def _require_non_empty_stress_map(
        cls, value: dict[str, float]
    ) -> dict[str, float]:
        if not value:
            raise ValueError(
                "must not be empty so Create retains explicit stress definitions "
                "for kinetic blocks."
            )
        return value


class StressValuesSection(StrictModConfigModel):
    """`[kinetics.stressValues]` table in `create-server.toml`."""

    v2: StressValuesV2Section


class KineticsSection(StrictModConfigModel):
    """`[kinetics]` table in `create-server.toml`."""

    disableStress: bool
    maxBeltLength: int = Field(ge=6)
    maxChainConveyorLength: int = Field(ge=6)
    maxChainConveyorConnections: int = Field(ge=2)
    crushingDamage: int = Field(ge=0)
    maxRotationSpeed: int = Field(ge=65)
    ignoreDeployerAttacks: DeployerAttackMode
    kineticValidationFrequency: int = Field(ge=6)
    crankHungerMultiplier: FiniteNumber = Field(ge=0.0, le=1.0)
    minimumWindmillSails: int = Field(ge=0)
    windmillSailsPerRPM: int = Field(ge=2)
    maxEjectorDistance: int = Field(ge=0)
    ejectorScanInterval: int = Field(ge=11)
    encasedFan: EncasedFanSection
    contraptions: ContraptionsSection
    stats: KineticsStatsSection
    stressValues: StressValuesSection


class FluidsSection(StrictModConfigModel):
    """`[fluids]` table in `create-server.toml`."""

    fluidTankCapacity: int = Field(ge=2)
    fluidTankMaxHeight: int = Field(ge=2)
    mechanicalPumpRange: int = Field(ge=2)
    hosePulleyRange: int = Field(ge=2)
    hosePulleyBlockThreshold: int = Field(ge=-1)
    fillInfinite: bool
    bottomlessFluidMode: BottomlessFluidMode
    fluidFillPlaceFluidSourceBlocks: bool
    pipesPlaceFluidSourceBlocks: bool


class LogisticsSection(StrictModConfigModel):
    """`[logistics]` table in `create-server.toml`."""

    defaultExtractionTimer: int = Field(ge=2)
    psiTimeout: int = Field(ge=2)
    mechanicalArmRange: int = Field(ge=2)
    packagePortRange: int = Field(ge=2)
    linkRange: int = Field(ge=2)
    displayLinkRange: int = Field(ge=2)
    vaultCapacity: int = Field(ge=1, le=2048)
    chainConveyorCapacity: int = Field(ge=2)
    brassTunnelTimer: int = Field(ge=1, le=10)
    factoryGaugeTimer: int = Field(ge=6)
    seatHostileMobs: bool


class SchematicannonSection(StrictModConfigModel):
    """`[schematics.schematicannon]` table in `create-server.toml`."""

    schematicannonDelay: int = Field(ge=2)
    schematicannonShotsPerGunpowder: int = Field(ge=2)


class SchematicsSection(StrictModConfigModel):
    """`[schematics]` table in `create-server.toml`."""

    creativePrintIncludesAir: bool
    maxSchematics: int = Field(ge=2)
    maxTotalSchematicSize: int = Field(ge=17)
    maxSchematicPacketSize: int = Field(ge=256, le=32767)
    schematicIdleTimeout: int = Field(ge=101)
    schematicannon: SchematicannonSection


class EquipmentSection(StrictModConfigModel):
    """`[equipment]` table in `create-server.toml`."""

    maxSymmetryWandRange: int = Field(ge=11)
    placementAssistRange: int = Field(ge=4)
    toolboxRange: int = Field(ge=2)
    airInBacktank: int = Field(ge=2)
    enchantedBacktankCapacity: int = Field(ge=2)
    maxExtendoGripActions: int = Field(ge=0)
    maxPotatoCannonShots: int = Field(ge=0)


class TrainStatsSection(StrictModConfigModel):
    """`[trains.trainStats]` table in `create-server.toml`."""

    trainTopSpeed: NonNegFinite
    trainTurningTopSpeed: NonNegFinite
    trainAcceleration: NonNegFinite


class PoweredTrainStatsSection(StrictModConfigModel):
    """`[trains.poweredTrainStats]` table in `create-server.toml`."""

    poweredTrainTopSpeed: NonNegFinite
    poweredTrainTurningTopSpeed: NonNegFinite
    poweredTrainAcceleration: NonNegFinite


class TrainsSection(StrictModConfigModel):
    """`[trains]` table in `create-server.toml`."""

    trainsCauseDamage: bool
    maxTrackPlacementLength: int = Field(ge=16, le=128)
    maxAssemblyLength: int = Field(ge=6)
    maxBogeyCount: int = Field(ge=2)
    manualTrainSpeedModifier: NonNegFinite
    trainStats: TrainStatsSection
    poweredTrainStats: PoweredTrainStatsSection


class CreateServerConfig(StrictModConfigModel):
    """Top-level schema for `world/serverconfig/create-server.toml`."""

    infrastructure: InfrastructureSection
    recipes: RecipesSection
    kinetics: KineticsSection
    fluids: FluidsSection
    logistics: LogisticsSection
    schematics: SchematicsSection
    equipment: EquipmentSection
    trains: TrainsSection
