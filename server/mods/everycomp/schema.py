"""Pydantic v2 validation schemas for Every Compat (`everycomp-*.toml`)."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import AfterValidator

from _bridge import NonEmptyStr, StrictModConfigModel

COMMON_REL_PATH = "config/everycomp-common.toml"
ENTRIES_REL_PATH = "config/everycomp-entries.toml"
HAZARDOUS_REL_PATH = "config/everycomp-hazardous.toml"

ModEntryBoolMap = dict[NonEmptyStr, dict[NonEmptyStr, bool]]


def _validate_regex_pattern(value: str) -> str:
    if not value.strip():
        raise ValueError(
            "must be a non-empty regex string so empty patterns do not "
            "unintentionally match all entries."
        )
    try:
        re.compile(value)
    except re.error as exc:
        raise ValueError(
            f"({value!r}) is not a valid regex ({exc}); invalid regexes can "
            "break conditional registration on startup."
        ) from exc
    return value


RegexPattern = Annotated[str, AfterValidator(_validate_regex_pattern)]


class CommonTooltipsSection(StrictModConfigModel):
    """`[general.tooltips]` table in `everycomp-common.toml`."""

    mod_origin_enabled: bool
    block_type_enabled: bool
    show_on_advanced_tooltips: bool


class CommonGeneralSection(StrictModConfigModel):
    """`[general]` table in `everycomp-common.toml`."""

    generate_dynamic_assets: bool
    creative_tab: bool
    tab_item_search: bool
    no_mod_creative_tab: bool
    generate_blocktype_tags: bool
    save_debug_resources: bool
    mod_version_check_packet: bool
    debug_packet: bool
    tooltips: CommonTooltipsSection


class EveryCompCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/everycomp-common.toml`."""

    general: CommonGeneralSection


class EntriesTypesSection(StrictModConfigModel):
    """`[types]` table in `everycomp-entries.toml`."""

    wood_type: ModEntryBoolMap
    leaves_type: ModEntryBoolMap


class EntriesEntriesSection(StrictModConfigModel):
    """`[entries]` table in `everycomp-entries.toml`."""

    wood_type: ModEntryBoolMap
    leaves_type: ModEntryBoolMap | None = None


class EveryCompEntriesConfig(StrictModConfigModel):
    """Top-level schema for `config/everycomp-entries.toml`."""

    types: EntriesTypesSection
    entries: EntriesEntriesSection


class BlacklistSection(StrictModConfigModel):
    """Regex blacklist section in `everycomp-hazardous.toml`."""

    blacklist: list[RegexPattern]


class HazardousOtherSection(StrictModConfigModel):
    """`[other]` table in `everycomp-hazardous.toml`."""

    include_all_wood_modules: bool


class EveryCompHazardousConfig(StrictModConfigModel):
    """Top-level schema for `config/everycomp-hazardous.toml`."""

    woodtype: BlacklistSection
    leavestype: BlacklistSection
    block: BlacklistSection
    entryset: BlacklistSection
    module: BlacklistSection
    other: HazardousOtherSection
