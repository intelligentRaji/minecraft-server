"""Deterministic Markdown rendering, sanitization, and status formatting for GitHub issues."""

from __future__ import annotations

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from mc_ai_sidecar.issues.schemas import (
    ALLOWED_ISSUE_LABELS_SET,
    MAX_FORMATTED_TITLE_LEN,
    PLAYER_REPORT_LABEL,
    IssueCategory,
    IssueReportRequest,
    IssueTriageDecision,
)

# Neutralizes GitHub @mentions (users/teams/orgs) while preserving emails like user@example.com.
MENTION_PATTERN = re.compile(r"(?<![A-Za-z0-9])@(?=[A-Za-z0-9])")
CODE_FENCE_PATTERN = re.compile(r"`{3,}|~{3,}")
MINECRAFT_UNSAFE_PATTERN = re.compile(r"§.|§|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")
BULLET_PREFIX_PATTERN = re.compile(r"^(?:[-*•]\s+)+")
PRIMARY_CATEGORY_LABELS: frozenset[str] = frozenset({"bug", "enhancement"})
CLOSED_REASON_LABELS: dict[str, str] = {
    "completed": "completed",
    "not_planned": "not planned",
    "duplicate": "duplicate",
}
DEFAULT_ISSUE_TITLE = "Player Issue Report"
MAX_COMMENT_SNIPPET_CHARS = 160
STATUS_LABEL_HINTS: tuple[str, ...] = ("in-progress", "wontfix", "planned", "fixed-next-restart", "confirmed")


@dataclass(frozen=True)
class GitHubComment:
    """Compact representation of a GitHub issue comment."""

    author: str
    body: str
    created_at: str


@dataclass(frozen=True)
class LiveGitHubIssue:
    """Live GitHub issue metadata and recent comments fetched for duplicate verification."""

    issue_number: int
    title: str
    body: str
    state: str
    state_reason: str | None
    labels: tuple[str, ...]
    html_url: str
    updated_at: str
    recent_comments: tuple[GitHubComment, ...] = ()


def sanitize_github_text(text: str) -> str:
    """Sanitize untrusted prose for GitHub Markdown bodies and comments."""
    escaped = html.escape(text.strip(), quote=False)
    no_fences = CODE_FENCE_PATTERN.sub("'''", escaped)
    no_images = no_fences.replace("![", "!\u200b[")
    return MENTION_PATTERN.sub("@\u200b", no_images)


def sanitize_minecraft_text(text: str) -> str:
    """Strip Minecraft formatting codes, control chars, and BiDi overrides for in-game chat."""
    cleaned = MINECRAFT_UNSAFE_PATTERN.sub("", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def sanitize_title(raw_title: str, *, fallback: str) -> str:
    """Clean, strip newlines/unsafe chars, and cap length for a plain-text GitHub issue title."""
    cleaned = sanitize_minecraft_text(raw_title)
    if not cleaned:
        cleaned = sanitize_minecraft_text(fallback)
    if not cleaned:
        cleaned = DEFAULT_ISSUE_TITLE
    if len(cleaned) <= MAX_FORMATTED_TITLE_LEN:
        return cleaned
    return cleaned[: MAX_FORMATTED_TITLE_LEN - 3].rstrip() + "..."


def _escape_table_cell(value: str) -> str:
    cleaned = sanitize_minecraft_text(value)
    if not cleaned:
        return "unknown"
    return cleaned.replace("|", "\\|").replace("`", "'")


def _format_detail_item(raw_item: str) -> str:
    collapsed = re.sub(r"\s+", " ", raw_item).strip()
    stripped = BULLET_PREFIX_PATTERN.sub("", collapsed)
    return sanitize_github_text(stripped)


def _format_health(health: float) -> str:
    return f"{health:.1f}".rstrip("0").rstrip(".")


def _format_blockquote(text: str) -> str:
    sanitized = sanitize_github_text(text)
    lines = sanitized.splitlines() or [""]
    return "\n".join(f"> {line}" for line in lines)


def normalize_labels(raw_labels: Sequence[str], *, category_hint: IssueCategory | None) -> list[str]:
    """Filter labels to the strict allowlist and always include player-report."""
    selected: list[str] = []
    seen: set[str] = set()

    for label in raw_labels:
        normalized = label.strip().lower()
        if normalized not in ALLOWED_ISSUE_LABELS_SET or normalized in seen:
            continue
        if normalized in PRIMARY_CATEGORY_LABELS and (PRIMARY_CATEGORY_LABELS & seen):
            continue
        seen.add(normalized)
        selected.append(normalized)

    if category_hint and category_hint not in seen and not (PRIMARY_CATEGORY_LABELS & seen):
        seen.add(category_hint)
        selected.append(category_hint)

    if PLAYER_REPORT_LABEL not in seen:
        selected.append(PLAYER_REPORT_LABEL)

    return selected


def _resolve_category_label(labels: Sequence[str], category_hint: IssueCategory | None) -> str:
    for label in labels:
        if label in PRIMARY_CATEGORY_LABELS:
            return label
    return category_hint or "bug"


def _format_utc_timestamp(reported_at: datetime) -> str:
    utc_dt = reported_at.astimezone(UTC) if reported_at.tzinfo else reported_at.replace(tzinfo=UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def render_new_issue_body(
    request: IssueReportRequest,
    decision: IssueTriageDecision,
    *,
    labels: Sequence[str],
    include_coords: bool,
    reported_at: datetime,
) -> str:
    """Render the standardized Section 4.5 Markdown body with deterministic server/player telemetry."""
    raw_summary = (decision.summary or "").strip() or request.raw_message
    summary_text = sanitize_github_text(raw_summary)
    detail_items = [item for raw_item in decision.details if (item := _format_detail_item(raw_item))]
    details_block = (
        "\n".join(f"- {item}" for item in detail_items) if detail_items else f"- {_format_detail_item(raw_summary)}"
    )

    ctx = request.context
    category = _resolve_category_label(labels, request.category_hint)
    reporter = _escape_table_cell(request.player_name)
    health_mode = f"`{_format_health(ctx.health)} HP` / `{_escape_table_cell(ctx.game_mode)}`"
    timestamp = _format_utc_timestamp(reported_at)

    rows = [
        ("Reporter", f"`{reporter}`"),
        ("Category", f"`{category}`"),
        ("Dimension", f"`{_escape_table_cell(ctx.dimension)}`"),
        ("Biome", f"`{_escape_table_cell(ctx.biome)}`"),
        ("Held Item", f"`{_escape_table_cell(ctx.held_item)}`"),
        ("Health / Mode", health_mode),
        ("Server Version", f"`{_escape_table_cell(ctx.server_version)}`"),
        ("Reported At (UTC)", f"`{timestamp}`"),
    ]
    if include_coords and ctx.coordinates is not None:
        coords = ctx.coordinates
        rows.insert(4, ("Coordinates", f"`{coords.x}, {coords.y}, {coords.z}`"))

    table_lines = [
        "| Field | Value |",
        "| :--- | :--- |",
        *(f"| **{field}** | {value} |" for field, value in rows),
    ]

    return "\n".join(
        [
            "## Summary",
            summary_text,
            "",
            "## Details & Context",
            details_block,
            "",
            f"> **Original In-Game Report (`{reporter}`):**",
            _format_blockquote(request.raw_message),
            "",
            "## Server & Player Data",
            *table_lines,
        ]
    )


def render_duplicate_comment(
    request: IssueReportRequest,
    *,
    include_coords: bool,
    reported_at: datetime,
) -> str:
    """Render the standardized Section 4.5 compact Additional Occurrence comment."""
    ctx = request.context
    reporter = _escape_table_cell(request.player_name)
    timestamp = _format_utc_timestamp(reported_at)

    headers = ["Dimension", "Biome", "Held Item", "Server Version", "Reported At (UTC)"]
    values = [
        f"`{_escape_table_cell(ctx.dimension)}`",
        f"`{_escape_table_cell(ctx.biome)}`",
        f"`{_escape_table_cell(ctx.held_item)}`",
        f"`{_escape_table_cell(ctx.server_version)}`",
        f"`{timestamp}`",
    ]
    if include_coords and ctx.coordinates is not None:
        coords = ctx.coordinates
        headers.insert(2, "Coordinates")
        values.insert(2, f"`{coords.x}, {coords.y}, {coords.z}`")

    header_row = "| " + " | ".join(headers) + " |"
    align_row = "| " + " | ".join(":---" for _ in headers) + " |"
    value_row = "| " + " | ".join(values) + " |"

    return "\n".join(
        [
            f"### Additional Occurrence (`{reporter}`)",
            _format_blockquote(request.raw_message),
            "",
            header_row,
            align_row,
            value_row,
        ]
    )


def build_live_status_summary(issue: LiveGitHubIssue) -> str:
    """Build a concise human-readable status string from live GitHub state, labels, and latest comment."""
    if issue.state == "closed":
        reason = CLOSED_REASON_LABELS.get(issue.state_reason or "")
        base = f"Closed ({reason})" if reason else "Closed"
    else:
        highlighted = [label for label in issue.labels if label.lower() in STATUS_LABEL_HINTS]
        base = f"Open ({', '.join(highlighted)})" if highlighted else "Open"

    non_bot_snippets: list[tuple[str, str]] = []
    for comment in issue.recent_comments:
        if comment.body.lstrip().startswith("### Additional Occurrence"):
            continue
        snippet = sanitize_minecraft_text(comment.body)
        if snippet:
            author = sanitize_minecraft_text(comment.author) or "unknown"
            non_bot_snippets.append((author, snippet))

    if not non_bot_snippets:
        return base

    latest_author, snippet = non_bot_snippets[-1]
    if len(snippet) > MAX_COMMENT_SNIPPET_CHARS:
        snippet = snippet[: MAX_COMMENT_SNIPPET_CHARS - 3].rstrip() + "..."
    return f"{base} — Latest update ({latest_author}): {snippet}"
