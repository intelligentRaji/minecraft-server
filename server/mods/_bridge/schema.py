"""Shared Pydantic v2 models, annotated types, and validation helpers for mod configs."""

from __future__ import annotations

import re
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

RESOURCE_LOCATION_RE = re.compile(r"^[a-z0-9_.-]+:[a-z0-9_./-]+$")


def _require_non_empty_str(value: str) -> str:
    if not value.strip():
        raise ValueError("must be a non-empty, non-whitespace string.")
    return value


def custom_value(expected: object, mod_default: object, reason: str) -> AfterValidator:
    """Pin a server-customized setting, rejecting any other value the mod would allow."""

    def check(value: object) -> object:
        if value != expected:
            raise ValueError(
                f"must be {expected!r} (server customization, mod default {mod_default!r}): "
                f"{reason} To change it on purpose, update the mod's schema.py as well."
            )
        return value

    return AfterValidator(check)


ResourceLocation = Annotated[str, Field(pattern=RESOURCE_LOCATION_RE.pattern)]
NonEmptyStr = Annotated[str, AfterValidator(_require_non_empty_str)]
FiniteNumber = Annotated[float, Field(allow_inf_nan=False)]


class StrictModConfigModel(BaseModel):
    """Base Pydantic v2 model for strict mod configuration schemas."""

    model_config = ConfigDict(extra="forbid", strict=True)


def format_pydantic_error(exc: ValidationError, source_label: str) -> list[str]:
    """Convert a Pydantic ValidationError into concise, self-explanatory error lines."""
    errors: list[str] = []
    for err in exc.errors():
        loc_parts = [str(part) for part in err.get("loc", ())]
        field_path = ".".join(loc_parts) if loc_parts else "<root>"
        msg = err.get("msg", "validation error")
        errors.append(f"{source_label} [{field_path}]: {msg}")
    return errors


def validate_pydantic_model(
    data: object,
    model_cls: type[BaseModel],
    source_label: str,
) -> list[str]:
    """Validate parsed config data against a Pydantic v2 model and return formatted errors."""
    try:
        model_cls.model_validate(data)
    except ValidationError as exc:
        return format_pydantic_error(exc, source_label)
    return []
