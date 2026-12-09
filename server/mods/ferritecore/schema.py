"""Pydantic v2 validation schema for `config/ferritecore-mixin.toml`."""

from __future__ import annotations

from typing import Self

from pydantic import model_validator

from _bridge import StrictModConfigModel

TARGET_REL_PATH = "config/ferritecore-mixin.toml"


class FerriteCoreMixinConfig(StrictModConfigModel):
    """Top-level schema for `config/ferritecore-mixin.toml`."""

    compactFastMap: bool
    useSmallThreadingDetector: bool
    cacheMultipartPredicates: bool
    multipartDeduplication: bool
    blockstateCacheDeduplication: bool
    modelResourceLocations: bool
    modelSides: bool
    replaceNeighborLookup: bool
    populateNeighborTable: bool
    replacePropertyMap: bool
    bakedQuadDeduplication: bool

    @model_validator(mode="after")
    def _validate_mixin_dependencies(self) -> Self:
        errors: list[str] = []
        if self.multipartDeduplication and not self.cacheMultipartPredicates:
            errors.append(
                "multipartDeduplication=true requires cacheMultipartPredicates=true "
                "because FerriteCore's multipart model deduplication relies on cached "
                "multipart predicate instances to safely share MultipartBakedModel "
                "objects across block states."
            )
        if self.replacePropertyMap and not self.replaceNeighborLookup:
            errors.append(
                "replacePropertyMap=true requires replaceNeighborLookup=true because "
                "FerriteCore omits per-state property maps and resolves blockstate "
                "properties directly from the replacement neighbor lookup table."
            )
        if errors:
            raise ValueError("; ".join(errors))
        return self
