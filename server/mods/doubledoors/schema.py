"""Pydantic v2 validation schema for `config/serilum/doubledoors.json`."""

from __future__ import annotations

from pydantic import Field, field_validator

from _bridge import RESOURCE_LOCATION_RE, StrictModConfigModel

CONFIG_REL_PATH = "config/serilum/doubledoors.json"


class BoolSettingEntry(StrictModConfigModel):
    """Serilum JSON boolean setting entry (`value` + optional `//` comment)."""

    comment: str = Field(default="", alias="//")
    value: bool


class RecursiveDistanceSettingEntry(StrictModConfigModel):
    """Serilum JSON integer setting entry bounded to `[1, 64]`."""

    comment: str = Field(default="", alias="//")
    value: int = Field(ge=1, le=64)


class DoorBlacklistSettingEntry(StrictModConfigModel):
    """Serilum JSON comma-separated Minecraft block ID blacklist entry."""

    comment: str = Field(default="", alias="//")
    value: str

    @field_validator("value")
    @classmethod
    def _validate_door_blacklist(cls, value: str) -> str:
        if value == "":
            return value

        tokens = [item.strip() for item in value.split(",")]
        if any(not token for token in tokens):
            raise ValueError(
                f"malformed comma-separated list {value!r}; whitespace-only strings and "
                "empty/trailing comma entries are rejected so Serilum does not ingest "
                "blank block identifiers."
            )

        invalid_tokens = [
            token for token in tokens if not RESOURCE_LOCATION_RE.match(token)
        ]
        if invalid_tokens:
            raise ValueError(
                f"invalid block ID(s) {invalid_tokens}; every entry must match Minecraft "
                "'namespace:path' format (^[a-z0-9_.-]+:[a-z0-9_./-]+$) so Double Doors "
                "reliably matches target block resource locations."
            )

        return value


class DoubleDoorsConfig(StrictModConfigModel):
    """Top-level schema for `config/serilum/doubledoors.json`."""

    comment: str = Field(default="", alias="//")
    enable_double_doors: BoolSettingEntry = Field(alias="Enable Double Doors")
    enableRecursiveOpening: BoolSettingEntry
    enableDoors: BoolSettingEntry
    enableFenceGates: BoolSettingEntry
    enableTrapdoors: BoolSettingEntry
    enableModIncompatibilityCheck: BoolSettingEntry
    recursiveOpeningMaxBlocksDistance: RecursiveDistanceSettingEntry
    doorBlockBlacklist: DoorBlacklistSettingEntry
