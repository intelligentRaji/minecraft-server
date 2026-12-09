"""Pydantic v2 validation schema for `config/botania-common.toml`."""

from __future__ import annotations

from pydantic import Field

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/botania-common.toml"


class BlockBreakingParticlesSection(StrictModConfigModel):
    """`[blockBreakingParticles]` table in `botania-common.toml`."""

    enabled: bool
    toolEnabled: bool


class ManaSpreadersSection(StrictModConfigModel):
    """`[manaSpreaders]` table in `botania-common.toml`."""

    silent: bool
    traceTime: int = Field(ge=1)


class HarvestLevelsSection(StrictModConfigModel):
    """`[harvestLevels]` table in `botania-common.toml`."""

    weightLens: int = Field(ge=0)
    boreLens: int = Field(ge=0)


class GardenOfGlassSection(StrictModConfigModel):
    """`[gardenOfGlass]` table in `botania-common.toml`."""

    spawnWithLexicon: bool
    islandScaleMultiplier: int = Field(ge=1, le=512)


class RannuncarpusSection(StrictModConfigModel):
    """`[rannuncarpus]` table in `botania-common.toml`."""

    itemBlacklist: list[str]
    modBlacklist: list[str]


class BotaniaCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/botania-common.toml`."""

    chargeAnimation: bool
    flowerBindingForceCheck: bool
    enderPickpocket: bool
    manaEnchanter: bool
    relics: bool
    invertMagnetRing: bool
    blockBreakingParticles: BlockBreakingParticlesSection
    manaSpreaders: ManaSpreadersSection
    harvestLevels: HarvestLevelsSection
    gardenOfGlass: GardenOfGlassSection
    rannuncarpus: RannuncarpusSection
