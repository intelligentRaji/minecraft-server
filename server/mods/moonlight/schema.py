"""Pydantic v2 validation schema for `config/moonlight-common.toml`."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Self

from pydantic import field_validator, model_validator

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/moonlight-common.toml"


class MoonlightGeneralSection(StrictModConfigModel):
    """`[general]` table in `moonlight-common.toml`."""

    clear_dynamic_resources: bool
    multi_threaded_generation: bool
    extra_debug: bool
    extra_children_debug: bool
    global_datapacks_folder: str

    @field_validator("global_datapacks_folder")
    @classmethod
    def _validate_global_datapacks_folder(cls, value: str) -> str:
        if value == "":
            return value
        normalized = value.replace("\\", "/")
        if (
            value.startswith("/")
            or Path(value).is_absolute()
            or ".." in PurePosixPath(normalized).parts
        ):
            raise ValueError(
                f"global_datapacks_folder ({value!r}) must be a relative path without '..' "
                "or a leading '/' so Moonlight Lib cannot escape the server data directory "
                "when loading global datapacks."
            )
        return value

    @model_validator(mode="after")
    def _validate_extra_children_debug_dependency(self) -> Self:
        if self.extra_children_debug and not self.extra_debug:
            raise ValueError(
                "[general].extra_children_debug=true requires [general].extra_debug=true "
                "because Moonlight Lib only logs BlockTypes' children into the dynamic "
                "registry dump when extra_debug is enabled."
            )
        return self


class MoonlightCommonConfig(StrictModConfigModel):
    """Top-level schema for `config/moonlight-common.toml`."""

    general: MoonlightGeneralSection
