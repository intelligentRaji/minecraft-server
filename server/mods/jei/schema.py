"""Pydantic v2 validation schema for JEI `jei-server.ini` files."""

from __future__ import annotations

from typing import Annotated

from pydantic import AfterValidator

from _bridge import StrictModConfigModel

DEFAULT_REL_PATH = "config/jei/server/world/default/jei-server.ini"
SERVER_REL_PATH = "world/serverconfig/jei/jei-server.ini"

VALID_BOOLEAN_STRINGS: frozenset[str] = frozenset({"true", "false"})


def _validate_strict_bool_str(value: str) -> str:
    if value not in VALID_BOOLEAN_STRINGS:
        raise ValueError(
            f"must be a strict boolean string ('true' or 'false') (got {value!r}) "
            "because mezz_config parses this setting into an IConfigValue<Boolean> "
            "controlling whether JEI cheat mode is granted."
        )
    return value


StrictBoolStr = Annotated[str, AfterValidator(_validate_strict_bool_str)]


class JeiPermissionsSection(StrictModConfigModel):
    """`[permissions]` section in `jei-server.ini`."""

    enableCheatModeForOp: StrictBoolStr
    enableCheatModeForCreative: StrictBoolStr
    enableCheatModeForGive: StrictBoolStr


class JeiServerConfig(StrictModConfigModel):
    """Top-level schema for `jei-server.ini`."""

    permissions: JeiPermissionsSection
