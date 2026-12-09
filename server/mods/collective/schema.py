"""Pydantic v2 validation schema for `config/serilum/collective.json`."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import Field, field_validator

from _bridge import StrictModConfigModel

REL_PATH = "config/serilum/collective.json"

LOCALE_RE: re.Pattern[str] = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")


class _CommentedEntry(StrictModConfigModel):
    """Base model for Serilum JSON setting objects with an optional string `//` comment."""

    comment: str = Field(default="", alias="//")


class BoolSettingEntry(_CommentedEntry):
    """Strict boolean setting entry in `collective.json`."""

    value: bool


class StrSettingEntry(_CommentedEntry):
    """String setting entry in `collective.json`."""

    value: str


class DelayMsSettingEntry(_CommentedEntry):
    """Bounded millisecond delay entry for `findABlockCheckAroundEntitiesDelayMs`."""

    value: int = Field(ge=0, le=3_600_000)


class GuiScaleSettingEntry(_CommentedEntry):
    """Bounded GUI scale entry for `configScreenGuiScale`."""

    value: int = Field(ge=0, le=10)


class ServerLanguageSettingEntry(_CommentedEntry):
    """Minecraft locale code entry for `serverLanguage`."""

    value: str

    @field_validator("value")
    @classmethod
    def _validate_locale(cls, value: str) -> str:
        if not LOCALE_RE.fullmatch(value):
            raise ValueError(
                "must be a non-empty Minecraft locale code matching "
                f"'^[a-z0-9]+(_[a-z0-9]+)*$' such as 'en_us' or 'de_de' (got {value!r}) "
                "so Collective resolves server-side Serilum mod translations deterministically."
            )
        return value


class TranslationModeSettingEntry(_CommentedEntry):
    """Enum entry for `itemNameTranslationMode`."""

    value: Literal["auto", "server", "client"]


class CollectiveConfig(StrictModConfigModel):
    """Top-level schema for `config/serilum/collective.json`."""

    comment: str = Field(default="", alias="//")
    disabledSerilumMods: StrSettingEntry
    enableUpdateChecker: BoolSettingEntry
    transferItemsBetweenReplacedEntities: BoolSettingEntry
    findABlockCheckAroundEntitiesDelayMs: DelayMsSettingEntry
    enablePatronPets: BoolSettingEntry
    commandsAskForConfirmation: BoolSettingEntry
    downloadNonEnglishTranslations: BoolSettingEntry
    pushTranslationResourcePack: BoolSettingEntry
    requireTranslationResourcePack: BoolSettingEntry
    serverLanguage: ServerLanguageSettingEntry
    itemNameTranslationMode: TranslationModeSettingEntry
    configScreenGuiScale: GuiScaleSettingEntry
    updateMinecraftWindowTitleInDevMode: BoolSettingEntry
