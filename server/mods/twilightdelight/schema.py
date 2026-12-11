"""Pydantic v2 validation schema for `config/twilightdelight-common.toml`."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/twilightdelight-common.toml"

EffectRange = Annotated[int, Field(ge=0, le=128)]
RichSoilTrials = Annotated[int, Field(ge=0, le=32)]


class TwilightDelightCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/twilightdelight-common.toml` (no tables; ranges from ForgeConfigSpec)."""

    effectRange: EffectRange
    auroraRange: EffectRange
    richSoilTrials: RichSoilTrials
