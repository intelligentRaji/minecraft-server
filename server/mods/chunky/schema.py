"""Pydantic v2 validation schema for Chunky `config.json`."""

from __future__ import annotations

from pydantic import Field

from _bridge import NonEmptyStr, StrictModConfigModel

TARGET_REL_PATH = "config.json"


class ChunkyConfig(StrictModConfigModel):
    """Top-level schema for Chunky `config.json`."""

    version: int = Field(ge=1)
    language: NonEmptyStr
    continueOnRestart: bool
    forceLoadExistingChunks: bool
    silent: bool
    updateInterval: int = Field(ge=1)
