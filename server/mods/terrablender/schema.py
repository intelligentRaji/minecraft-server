"""Pydantic v2 validation schema for `config/terrablender.toml`."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/terrablender.toml"

RegionSize = Annotated[int, Field(ge=2, le=6)]
RegionWeight = Annotated[int, Field(ge=0, le=2_147_483_647)]


class GeneralSection(StrictModConfigModel):
    """Empty `[general]` category header table in `terrablender.toml`."""


class GenerationSettingsSection(StrictModConfigModel):
    """`[generation_settings]` table in `terrablender.toml`."""

    overworld_region_size: RegionSize
    nether_region_size: RegionSize
    vanilla_overworld_region_weight: RegionWeight
    vanilla_nether_region_weight: RegionWeight


class TerraBlenderConfig(StrictModConfigModel):
    """Top-level schema for `config/terrablender.toml`."""

    general: GeneralSection
    generation_settings: GenerationSettingsSection
