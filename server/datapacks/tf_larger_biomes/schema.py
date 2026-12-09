"""Pydantic v2 validation schemas for static `tf_larger_biomes` datapack JSON."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from _bridge.models import ResourceLocation

TARGET_REL_PATH = "data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json"

MIN_ZOOM_LAYERS = 6  # Vanilla Twilight Forest baseline (1x width / 1x area)
MAX_ZOOM_LAYERS = 9  # Up to +3 extra zoom layers (8x width / 64x area)
REQUIRED_LAYER_TYPES: frozenset[str] = frozenset({
    "twilightforest:random_biomes",
    "twilightforest:key_biomes",
    "twilightforest:companion_biomes",
    "twilightforest:stabilize",
    "twilightforest:border",
})


class CompanionMapping(BaseModel):
    """Key-to-companion biome pairing in `twilightforest:companion_biomes`."""

    model_config = ConfigDict(extra="forbid", strict=True)

    companion: ResourceLocation
    key: ResourceLocation


class RandomBiomesLayer(BaseModel):
    """Base `twilightforest:random_biomes` layer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:random_biomes"]
    common_biomes: list[ResourceLocation] = Field(min_length=1)
    rare_biome_chance: int = Field(ge=1)
    rare_biomes: list[ResourceLocation] = Field(min_length=1)
    salt: int = Field(ge=1)


class KeyBiomesLayer(BaseModel):
    """`twilightforest:key_biomes` progression anchor layer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:key_biomes"]
    parent: BiomeLayerNode
    key_biomes: list[ResourceLocation] = Field(min_length=1)
    salt: int = Field(ge=1)


class CompanionBiomesLayer(BaseModel):
    """`twilightforest:companion_biomes` surrounding biome layer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:companion_biomes"]
    parent: BiomeLayerNode
    keys_to_companions: list[CompanionMapping] = Field(min_length=1)
    salt: int = Field(ge=1)


class StabilizeLayer(BaseModel):
    """`twilightforest:stabilize` landmark grid stabilization layer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:stabilize"]
    parent: BiomeLayerNode
    salt: int = Field(ge=1)


class BorderLayer(BaseModel):
    """`twilightforest:border` ring layer (e.g., thornlands around final_plateau)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:border"]
    parent: BiomeLayerNode
    bordering_biome: ResourceLocation
    target_biome: ResourceLocation
    salt: int = Field(ge=1)


class ZoomLayer(BaseModel):
    """`twilightforest:zoom` 2x spatial scaling layer."""

    model_config = ConfigDict(extra="forbid", strict=True)

    layer_type: Literal["twilightforest:zoom"]
    parent: BiomeLayerNode
    fuzzy: bool
    salt: int = Field(ge=1)


BiomeLayerNode = Annotated[
    RandomBiomesLayer
    | KeyBiomesLayer
    | CompanionBiomesLayer
    | StabilizeLayer
    | BorderLayer
    | ZoomLayer,
    Field(discriminator="layer_type"),
]

KeyBiomesLayer.model_rebuild()
CompanionBiomesLayer.model_rebuild()
StabilizeLayer.model_rebuild()
BorderLayer.model_rebuild()
ZoomLayer.model_rebuild()


class RandomForestBiomesStack(ZoomLayer):
    """Top-level validator for `random_forest_biomes.json` enforcing stack & zoom invariants."""

    @model_validator(mode="after")
    def _validate_layer_stack_invariants(self) -> RandomForestBiomesStack:
        seen_types: set[str] = set()
        zoom_count = 0
        current: BiomeLayerNode | None = self

        while current is not None:
            seen_types.add(current.layer_type)
            if isinstance(current, ZoomLayer):
                zoom_count += 1
            current = None if isinstance(current, RandomBiomesLayer) else current.parent

        missing = sorted(REQUIRED_LAYER_TYPES - seen_types)
        if missing:
            raise ValueError(
                f"random_forest_biomes.json is missing required Twilight Forest progression "
                f"layer(s): {', '.join(missing)} (removing core layers breaks boss biomes "
                "and landmark placement)."
            )

        if zoom_count < MIN_ZOOM_LAYERS or zoom_count > MAX_ZOOM_LAYERS:
            raise ValueError(
                f"Total twilightforest:zoom layers must be within [{MIN_ZOOM_LAYERS}, "
                f"{MAX_ZOOM_LAYERS}] (got {zoom_count}; vanilla has {MIN_ZOOM_LAYERS}) "
                "because each zoom layer doubles biome width (4x area) and > 3 extra zooms "
                "push boss biomes too far apart inside bounded worlds (e.g. prod's "
                "40,000 x 40,000 worldborder)."
            )
        return self
