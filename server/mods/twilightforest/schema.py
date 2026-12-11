"""Pydantic v2 validation schema for `config/twilightforest-common.toml`."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, field_validator

from _bridge import (
    RESOURCE_LOCATION_RE,
    FiniteNumber,
    NonEmptyStr,
    StrictModConfigModel,
)

TARGET_REL_PATH = "config/twilightforest-common.toml"

MagicTreeRange = Annotated[int, Field(ge=1, le=128)]


class DimensionSettingsSection(StrictModConfigModel):
    """`["Dimension Settings"]` table in `twilightforest-common.toml`."""

    newPlayersSpawnInTF: bool
    portalForNewPlayer: bool


class UncraftingTableSection(StrictModConfigModel):
    """`["Uncrafting Table"]` table in `twilightforest-common.toml`."""

    uncraftingXpCostMultiplier: FiniteNumber = Field(ge=0.0)
    repairingXpCostMultiplier: FiniteNumber = Field(ge=0.0)
    disableUncraftingRecipes: list[NonEmptyStr]
    flipRecipeList: bool
    blacklistedUncraftingModIds: list[NonEmptyStr]
    flipIdList: bool
    enableShapelessCrafting: bool
    disableUncrafting: bool
    disableUncraftingTable: bool


class MagicTreesSection(StrictModConfigModel):
    """`["Magic Trees"]` table in `twilightforest-common.toml`."""

    disableTimeCore: bool
    timeCoreRange: MagicTreeRange
    disableTransformationCore: bool
    transformationCoreRange: MagicTreeRange
    disableMiningCore: bool
    miningCoreRange: MagicTreeRange
    disableSortingCore: bool
    sortingCoreRange: MagicTreeRange


class ShieldParryingSection(StrictModConfigModel):
    """`["Shield Parrying"]` table in `twilightforest-common.toml`."""

    parryNonTwilightAttacks: bool
    shieldParryTicksArrow: int = Field(ge=0)


class TwilightForestCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/twilightforest-common.toml`."""

    originDimension: str
    allowPortalsInOtherDimensions: bool
    adminOnlyPortals: bool
    disablePortalCreation: bool
    checkPortalDestination: bool
    portalLightning: bool
    shouldReturnPortalBeUsable: bool
    portalUnlockedByAdvancement: str
    maxPortalSize: int = Field(ge=4)
    uuid_locking: bool
    skull_candles: bool
    default_item_enchantments: bool
    boss_drop_chests: bool
    cloudBlockPrecipitationDistance: int = Field(ge=0)
    dimension_settings: DimensionSettingsSection = Field(alias="Dimension Settings")
    uncrafting_table: UncraftingTableSection = Field(alias="Uncrafting Table")
    magic_trees: MagicTreesSection = Field(alias="Magic Trees")
    shield_parrying: ShieldParryingSection = Field(alias="Shield Parrying")

    @field_validator("originDimension")
    @classmethod
    def _validate_origin_dimension(cls, value: str) -> str:
        if not RESOURCE_LOCATION_RE.match(value):
            raise ValueError(
                f"must be a valid resource location 'namespace:path' (got {value!r}) "
                "because Twilight Forest resolves the origin/return dimension via a "
                "non-empty Minecraft ResourceLocation (e.g. 'minecraft:overworld')."
            )
        return value

    @field_validator("portalUnlockedByAdvancement")
    @classmethod
    def _validate_portal_advancement(cls, value: str) -> str:
        if value != "" and not RESOURCE_LOCATION_RE.match(value):
            raise ValueError(
                f"must be empty or a valid resource location 'namespace:path' (got {value!r}) "
                "because portal progression gating requires either an empty string (unlocked) "
                "or a valid Minecraft advancement ResourceLocation."
            )
        return value
