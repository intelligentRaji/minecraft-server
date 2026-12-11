"""Pydantic v2 validation schema for `config/farmersrespite-common.toml`."""

from __future__ import annotations

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/farmersrespite-common.toml"


class SettingsSection(StrictModConfigModel):
    """`[settings]` table in `farmersrespite-common.toml`."""

    enableBoneMealTeaBush: bool
    enableBoneMealCoffeeBush: bool


class FarmersRespiteCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/farmersrespite-common.toml`."""

    settings: SettingsSection
