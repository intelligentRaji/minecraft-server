"""Pydantic v2 validation schemas for CoreCommands `config.json` and `rules.json`."""

from __future__ import annotations

from pydantic import ConfigDict, RootModel

from _bridge import NonEmptyStr, StrictModConfigModel

CONFIG_REL_PATH = "config.json"
RULES_REL_PATH = "rules.json"


class CoreCommandsConfig(StrictModConfigModel):
    """Top-level schema for CoreCommands `config.json`."""

    backCommandEnabled: bool
    comment_backCommand: str = ""


class CoreCommandsRules(RootModel[list[NonEmptyStr]]):
    """Top-level schema for CoreCommands `rules.json` (ordered list of non-empty rule strings)."""

    model_config = ConfigDict(strict=True)
