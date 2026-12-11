"""Pydantic v2 validation schemas for the `farmersrespite_kettle_fix` loot table."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TARGET_REL_PATH = "data/farmersrespite/loot_tables/blocks/kettle.json"


class CopyNameFunction(BaseModel):
    """Only `minecraft:copy_name`: `farmersrespite:copy_meal` fails to parse in 2.1.2."""

    model_config = ConfigDict(extra="forbid", strict=True)

    function: Literal["minecraft:copy_name"]
    source: Literal["block_entity"]


class KettleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    type: Literal["minecraft:item"]
    name: Literal["farmersrespite:kettle"]
    functions: list[CopyNameFunction] = Field(min_length=1, max_length=1)


class SurvivesExplosionCondition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    condition: Literal["minecraft:survives_explosion"]


class KettlePool(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    rolls: Literal[1]
    entries: list[KettleEntry] = Field(min_length=1, max_length=1)
    conditions: list[SurvivesExplosionCondition] = Field(min_length=1, max_length=1)


class KettleLootTable(BaseModel):
    """Block loot table that drops exactly one kettle."""

    model_config = ConfigDict(extra="forbid", strict=True)

    type: Literal["minecraft:block"]
    pools: list[KettlePool] = Field(min_length=1, max_length=1)
