"""Pydantic v2 validation schema for `ChickenChunks.cfg` static administrator settings."""

from __future__ import annotations

from typing import Self

from pydantic import Field, field_validator, model_validator

from _bridge import StrictModConfigModel

MAX_OFFLINE_TIMEOUT_MINUTES = 60
MAX_TOTAL_ALLOWED_CHUNKS = 25
MAX_CHUNKS_PER_LOADER = 25

EXPECTED_TYPE_PREFIXES: dict[str, str] = {
    "opsBypassRestrictions": "B",
    "opsAccessAllLoaders": "B",
    "allowOffline": "B",
    "offlineTimeout": "I",
    "totalAllowedChunks": "I",
    "chunksPerLoader": "I",
}


class ChickenChunksStaticConfig(StrictModConfigModel):
    """Top-level static administrator settings for `ChickenChunks.cfg`."""

    opsBypassRestrictions: bool
    opsAccessAllLoaders: bool
    allowOffline: bool
    offlineTimeout: int = Field(ge=0, le=MAX_OFFLINE_TIMEOUT_MINUTES)
    totalAllowedChunks: int = Field(ge=1, le=MAX_TOTAL_ALLOWED_CHUNKS)
    chunksPerLoader: int = Field(ge=1, le=MAX_CHUNKS_PER_LOADER)

    @field_validator("opsBypassRestrictions")
    @classmethod
    def _validate_ops_cannot_bypass(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(
                f"opsBypassRestrictions must be 'false' (got {value!r}) so OP players "
                "remain subject to the server's chunkloading caps."
            )
        return value

    @field_validator("allowOffline")
    @classmethod
    def _validate_offline_disabled(cls, value: bool) -> bool:
        if value is not False:
            raise ValueError(
                f"allowOffline must be 'false' (got {value!r}) so chunkloaders unload "
                "when their owner is offline to protect server TPS/RAM."
            )
        return value

    @model_validator(mode="after")
    def _validate_loader_within_player_quota(self) -> Self:
        if self.chunksPerLoader > self.totalAllowedChunks:
            raise ValueError(
                f"chunksPerLoader ({self.chunksPerLoader}) must not exceed "
                f"totalAllowedChunks ({self.totalAllowedChunks}) so a single loader "
                "fits within a player's chunk quota."
            )
        return self
