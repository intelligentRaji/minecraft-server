"""Pydantic v2 validation schemas for Jade `server-plugin-overrides.json` and `sort-order.json`."""

from __future__ import annotations

from pydantic import ConfigDict, RootModel

from _bridge import FiniteNumber, NonEmptyStr

OVERRIDES_REL_PATH = "server-plugin-overrides.json"
SORT_ORDER_REL_PATH = "sort-order.json"

type JadeOverrideValue = (
    bool
    | FiniteNumber
    | str
    | list[JadeOverrideValue]
    | dict[NonEmptyStr, JadeOverrideValue]
    | None
)


class JadeServerPluginOverrides(RootModel[dict[NonEmptyStr, JadeOverrideValue]]):
    """Schema for `server-plugin-overrides.json` mapping plugin/option IDs to JSON values."""

    model_config = ConfigDict(strict=True)


class JadeSortOrder(RootModel[dict[NonEmptyStr, FiniteNumber | None]]):
    """Schema for `sort-order.json` mapping provider IDs to nullable finite numeric weights."""

    model_config = ConfigDict(strict=True)
