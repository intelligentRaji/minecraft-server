"""Pydantic v2 validation schema for `attributefix.json`."""

from __future__ import annotations

from pydantic import model_validator

from _bridge import FiniteNumber, NonEmptyStr, StrictModConfigModel

TARGET_REL_PATH = "attributefix.json"


class AttributeBound(StrictModConfigModel):
    """`min` or `max` clamp bound for an AttributeFix attribute override."""

    default: FiniteNumber
    value: FiniteNumber


class AttributeEntry(StrictModConfigModel):
    """Single attribute override entry under `attributes` in `attributefix.json`."""

    enabled: bool
    min: AttributeBound
    max: AttributeBound

    @model_validator(mode="after")
    def _validate_clamp_intervals(self) -> AttributeEntry:
        def _fmt(v: float) -> int | float:
            return int(v) if v.is_integer() else v

        if self.min.default > self.max.default:
            raise ValueError(
                f"min.default ({_fmt(self.min.default)}) > max.default ({_fmt(self.max.default)}), "
                "because a minimum bound greater than the maximum bound creates an invalid "
                "clamp interval that breaks AttributeFix's attribute range enforcement in-game."
            )
        if self.min.value > self.max.value:
            raise ValueError(
                f"min.value ({_fmt(self.min.value)}) > max.value ({_fmt(self.max.value)}), "
                "because a minimum bound greater than the maximum bound creates an invalid "
                "clamp interval that breaks AttributeFix's attribute range enforcement in-game."
            )
        return self


class AttributeFixConfig(StrictModConfigModel):
    """Top-level schema for `attributefix.json`."""

    attributes: dict[NonEmptyStr, AttributeEntry]
