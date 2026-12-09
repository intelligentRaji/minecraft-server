"""Pydantic v2 validation schema for `mcissuereporter-common.toml`."""

from __future__ import annotations

from pydantic import Field, model_validator

from _bridge import StrictModConfigModel

CONFIG_FILENAME = "mcissuereporter-common.toml"


class SidecarSection(StrictModConfigModel):
    """`[sidecar]` table in `mcissuereporter-common.toml`."""

    timeoutMs: int = Field(ge=1000, le=60000)


class ReportingSection(StrictModConfigModel):
    """`[reporting]` table in `mcissuereporter-common.toml`."""

    includeCoordinates: bool
    minMessageLength: int = Field(ge=1, le=200)
    maxMessageLength: int = Field(ge=50, le=2000)

    @model_validator(mode="after")
    def _validate_message_length_order(self) -> ReportingSection:
        if self.minMessageLength > self.maxMessageLength:
            raise ValueError(
                f"'reporting.minMessageLength' ({self.minMessageLength}) must be <= "
                f"'reporting.maxMessageLength' ({self.maxMessageLength}) because "
                "IssueMessageValidator rejects every /issue description when the minimum "
                "length exceeds the maximum length."
            )
        return self


class LimitsSection(StrictModConfigModel):
    """`[limits]` table in `mcissuereporter-common.toml`."""

    cooldownSeconds: int = Field(ge=0, le=3600)
    dailyRequestLimit: int = Field(ge=0, le=100)
    blockConcurrentRequests: bool


class McIssueReporterCommonConfig(StrictModConfigModel):
    """Top-level schema for `mcissuereporter-common.toml`."""

    sidecar: SidecarSection
    reporting: ReportingSection
    limits: LimitsSection
