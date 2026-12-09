"""Pydantic v2 validation schema for `config/sliceanddice-common.toml`."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/sliceanddice-common.toml"

HeatCondition = Literal["NONE", "HEATED", "SUPERHEATED"]


class HarvesterSection(StrictModConfigModel):
    """`[harvester]` table in `sliceanddice-common.toml`."""

    uses_knife: bool


class SlicerSection(StrictModConfigModel):
    """`[slicer]` table in `sliceanddice-common.toml`."""

    consume_tool_durability: bool
    ignore_rotation: bool
    jei_show_converted_recipes: bool


class BasinCookingSection(StrictModConfigModel):
    """`[basin_cooking]` table in `sliceanddice-common.toml`."""

    enabled: bool
    replace_fluid_containers: bool
    heat_condition: HeatCondition


class SprinklerSection(StrictModConfigModel):
    """`[sprinkler]` table in `sliceanddice-common.toml`."""

    fluid_capacity: int = Field(ge=10, le=2048)
    fluid_per_use: int = Field(ge=0, le=2048)
    horizontal_range: int = Field(ge=1, le=32)


class SliceAndDiceCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/sliceanddice-common.toml`."""

    harvester: HarvesterSection
    slicer: SlicerSection
    basin_cooking: BasinCookingSection
    sprinkler: SprinklerSection
