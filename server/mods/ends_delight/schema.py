"""Pydantic v2 validation schema for `config/ends_delight-common.toml`."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import ResourceLocation, StrictModConfigModel

TARGET_REL_PATH = "config/ends_delight-common.toml"
SECTION_NAME = "Configs for End's Delight"

TeleportRangeSize = Annotated[int, Field(ge=1, le=32)]
TeleportMaxHeight = Annotated[int, Field(ge=1, le=64)]


class EndsDelightSection(StrictModConfigModel):
    """`["Configs for End's Delight"]` table in `ends_delight-common.toml`."""

    allowedMobs: list[ResourceLocation]
    enableGristleTeleport: bool
    teleportRangeSize: TeleportRangeSize
    teleportMaxHeight: TeleportMaxHeight


class EndsDelightCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/ends_delight-common.toml`."""

    configs: EndsDelightSection = Field(alias=SECTION_NAME)
