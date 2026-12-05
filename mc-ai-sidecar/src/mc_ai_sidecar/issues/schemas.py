"""Pydantic contracts for /api/v1/issues requests, ADK triage output, and responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

type IssueCategory = Literal["bug", "enhancement"]
type AllowedIssueLabel = Literal[
    "bug",
    "enhancement",
    "mod-conflict",
    "performance",
    "docs",
    "player-report",
]
type TriageDecisionKind = Literal["CREATE_NEW", "DUPLICATE_FOUND", "NOT_AN_ISSUE"]
type IssueOutcome = Literal["created", "duplicate", "not_an_issue", "rate_limited"]
type IssueState = Literal["open", "closed"]
type IssueSyncStatus = Literal["synced", "not_modified", "skipped"]

PLAYER_REPORT_LABEL: AllowedIssueLabel = "player-report"
ALLOWED_ISSUE_LABELS: tuple[AllowedIssueLabel, ...] = (
    "bug",
    "enhancement",
    "mod-conflict",
    "performance",
    "docs",
    "player-report",
)
ALLOWED_ISSUE_LABELS_SET: frozenset[str] = frozenset(ALLOWED_ISSUE_LABELS)

MIN_RAW_MESSAGE_LEN = 10
MAX_RAW_MESSAGE_LEN = 500
MAX_FORMATTED_TITLE_LEN = 120


class PlayerCoordinates(BaseModel):
    """Optional integer block coordinates of the reporting player."""

    x: int
    y: int
    z: int


class PlayerContext(BaseModel):
    """Lightweight live ServerPlayer snapshot captured in Java (< 1 ms)."""

    dimension: str = Field(min_length=1, max_length=128)
    biome: str = Field(min_length=1, max_length=128)
    held_item: str = Field(min_length=1, max_length=128)
    health: float = Field(ge=0.0, allow_inf_nan=False)
    game_mode: str = Field(min_length=1, max_length=32)
    coordinates: PlayerCoordinates | None = None
    server_version: str = Field(min_length=1, max_length=128)


class IssueReportRequest(BaseModel):
    """Payload sent by mc-issue-reporter to POST /api/v1/issues."""

    player_uuid: str = Field(min_length=1, max_length=64)
    player_name: str = Field(min_length=1, max_length=64)
    category_hint: IssueCategory | None = None
    raw_message: str = Field(min_length=MIN_RAW_MESSAGE_LEN, max_length=MAX_RAW_MESSAGE_LEN)
    context: PlayerContext

    @field_validator("raw_message")
    @classmethod
    def _strip_and_validate_message(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < MIN_RAW_MESSAGE_LEN:
            raise ValueError(f"raw_message must be at least {MIN_RAW_MESSAGE_LEN} non-whitespace characters.")
        return stripped


class IssueTriageDecision(BaseModel):
    """Strict structured output emitted by the Google ADK IssueReporterAgent."""

    decision: TriageDecisionKind
    duplicate_issue_number: int | None = None
    duplicate_explanation: str | None = None
    formatted_title: str | None = None
    summary: str | None = None
    details: list[str] = Field(default_factory=list)
    labels: list[AllowedIssueLabel] = Field(default_factory=list)
    player_guidance: str | None = None


class IssueReportResponse(BaseModel):
    """Pure structured response returned by POST /api/v1/issues (zero UI markup)."""

    outcome: IssueOutcome
    issue_number: int | None = None
    title: str | None = None
    issue_state: IssueState | None = None
    status_summary: str | None = None
    url: str | None = None
    message: str
    retry_after_seconds: int | None = None


class IssueSyncResponse(BaseModel):
    """Summary returned by startup/periodic sync and POST /api/v1/issues/sync."""

    status: IssueSyncStatus
    fetched_count: int
    embedded_count: int
