"""Pydantic v2 validation schemas for Curios static configs."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from _bridge import StrictModConfigModel

COMMON_REL_PATH = "config/curios-common.toml"
SERVER_REL_PATH = "world/serverconfig/curios-server.toml"

KeepCuriosMode = Literal["ON", "DEFAULT", "OFF"]


class CuriosCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/curios-common.toml`."""

    slots: list[str]


class CuriosExperimentalMenuSection(StrictModConfigModel):
    """`[menu.experimental]` table in `curios-server.toml`."""

    minimumColumns: int = Field(ge=1, le=8)
    maxSlotsPerPage: int = Field(ge=1, le=48)


class CuriosMenuSection(StrictModConfigModel):
    """`[menu]` table in `curios-server.toml`."""

    enableLegacyMenu: bool
    experimental: CuriosExperimentalMenuSection


class CuriosServerConfig(StrictModConfigModel):
    """Top-level schema for `world/serverconfig/curios-server.toml`."""

    keepCurios: KeepCuriosMode
    menu: CuriosMenuSection
