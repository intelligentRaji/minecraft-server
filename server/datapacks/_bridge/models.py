"""Shared Pydantic v2 models and Minecraft 1.20.1 datapack invariants."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

MC_1_20_1_PACK_FORMAT = 15

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MOD_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
RESOURCE_LOCATION_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")

PackMode = Literal["static", "compiled"]
ReloadScope = Literal["reload", "restart", "restart_new_chunks"]
ResourceLocation = Annotated[str, Field(pattern=RESOURCE_LOCATION_RE.pattern)]


class DatapackManifest(BaseModel):
    """Declarative metadata declared in `server/datapacks/<slug>/manifest.toml`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    slug: str
    description: str
    pack_format: Literal[15] = MC_1_20_1_PACK_FORMAT
    mode: PackMode
    required_mods: list[str] = Field(default_factory=list)
    reload_scope: ReloadScope

    @field_validator("slug")
    @classmethod
    def _validate_slug(cls, value: str) -> str:
        if not SLUG_RE.match(value):
            raise ValueError(
                f"slug '{value}' must match '{SLUG_RE.pattern}' so it forms a valid "
                "lowercase Minecraft datapack directory name."
            )
        return value

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError(
                "description must be a non-empty string so Minecraft displays a clear "
                "datapack summary in pack.mcmeta and /datapack list."
            )
        return value

    @field_validator("required_mods")
    @classmethod
    def _validate_required_mods(cls, value: list[str]) -> list[str]:
        seen: set[str] = set()
        for mod_id in value:
            if not MOD_ID_RE.match(mod_id):
                raise ValueError(
                    f"required_mods entry '{mod_id}' must be a valid lowercase Forge modId "
                    f"matching '{MOD_ID_RE.pattern}'."
                )
            if mod_id == "minecraft":
                raise ValueError(
                    "required_mods must not include 'minecraft' because vanilla Minecraft "
                    "is always present; list only modded dependencies from data/mods/."
                )
            if mod_id in seen:
                raise ValueError(
                    f"required_mods contains duplicate modId '{mod_id}'."
                )
            seen.add(mod_id)
        return value


class PackMetaSection(BaseModel):
    """`pack` table inside Minecraft 1.20.1 `pack.mcmeta`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    pack_format: Literal[15]
    description: str

    @field_validator("description")
    @classmethod
    def _validate_description(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("pack.description must be a non-empty string.")
        return value


class PackMcmeta(BaseModel):
    """Top-level schema for Minecraft 1.20.1 `pack.mcmeta`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    pack: PackMetaSection


def format_pydantic_error(exc: ValidationError, source_label: str) -> list[str]:
    """Convert a Pydantic ValidationError into concise, self-explanatory error lines."""
    errors: list[str] = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", ())]
        field_path = ".".join(loc_parts) if loc_parts else "<root>"
        msg = err.get("msg", "validation error")
        errors.append(f"{source_label} [{field_path}]: {msg}")
    return errors
