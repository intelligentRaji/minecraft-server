"""Pydantic v2 validation schemas for ModernFix static configs."""

from __future__ import annotations

from pydantic import ConfigDict, RootModel, field_validator

from _bridge import NonEmptyStr, StrictModConfigModel

COMMON_REL_PATH = "modernfix-common.toml"
MIXINS_REL_PATH = "modernfix-mixins.properties"

VALID_STABILITY_LEVELS: frozenset[str] = frozenset({
    "GA",
    "BETA",
    "ALPHA",
})

VALID_PROPERTY_BOOLEANS: frozenset[str] = frozenset({
    "true",
    "false",
})


class ModernFixCommonConfig(StrictModConfigModel):
    """Top-level schema for `modernfix-common.toml`."""

    blacklist_async_jei_plugins: list[NonEmptyStr]


class ModernFixMixinsProperties(RootModel[dict[str, str]]):
    """Validated key/value mapping parsed from `modernfix-mixins.properties`."""

    model_config = ConfigDict(strict=True)

    @field_validator("root")
    @classmethod
    def _validate_properties(cls, props: dict[str, str]) -> dict[str, str]:
        errors: list[str] = []
        for key, value in props.items():
            if key == "stability_level":
                if value not in VALID_STABILITY_LEVELS:
                    errors.append(
                        f"stability_level must be one of {sorted(VALID_STABILITY_LEVELS)} "
                        f"(got {value!r}) so ModernFix enables only recognized feature "
                        "stability tiers."
                    )
            elif key.startswith("mixin.") and len(key) > len("mixin."):
                if value not in VALID_PROPERTY_BOOLEANS:
                    errors.append(
                        f"{key} must be 'true' or 'false' (got {value!r}) so ModernFix can "
                        "deterministically toggle the mixin rule."
                    )
            else:
                errors.append(
                    f"unexpected property key {key!r} (only 'mixin.*' boolean flags and "
                    "'stability_level' are permitted in modernfix-mixins.properties so "
                    "unvalidated or secret keys are never committed)."
                )
        if errors:
            raise ValueError("; ".join(errors))
        return props
