"""Pydantic v2 validation schema for Just Enough Resources (JER) TOML configs."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import StrictModConfigModel

COMMON_REL_PATH = "config/jeresources-common.toml"
MAIN_REL_PATH = "config/jeresources.toml"

GridCount = Annotated[int, Field(ge=1, le=4)]


class JeResourcesConfig(StrictModConfigModel):
    """Schema for `config/jeresources-common.toml` and `config/jeresources.toml`."""

    itemsPerColumn: GridCount
    itemsPerRow: GridCount
    diyData: bool
    showDevData: bool
    enchantsBlacklist: list[str]
    hiddenTabs: list[str]
    dimensionsBlacklist: list[int]
    disableLootManagerReloading: bool
