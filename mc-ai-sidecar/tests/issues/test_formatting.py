"""Direct unit tests for GitHub Markdown sanitization, label guards, and standardized templates."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from mc_ai_sidecar.issues.formatting import (
    GitHubComment,
    LiveGitHubIssue,
    build_live_status_summary,
    normalize_labels,
    render_duplicate_comment,
    render_new_issue_body,
    sanitize_github_text,
    sanitize_minecraft_text,
    sanitize_title,
)
from mc_ai_sidecar.issues.schemas import (
    IssueCategory,
    IssueReportRequest,
    IssueTriageDecision,
    PlayerContext,
    PlayerCoordinates,
)

FIXED_AT = datetime(2026, 12, 5, 12, 30, 0, tzinfo=UTC)


def _sample_request(*, with_coords: bool = True) -> IssueReportRequest:
    return IssueReportRequest(
        player_uuid="069a79f4-44e9-4726-a5be-fca90e38aaf5",
        player_name="Wakaria",
        category_hint="bug",
        raw_message="waystone in twilight forest teleports me under ground @everyone",
        context=PlayerContext(
            dimension="twilightforest:twilight_forest",
            biome="twilightforest:firefly_forest",
            held_item="waystones:warp_stone",
            health=14.0,
            game_mode="survival",
            coordinates=PlayerCoordinates(x=120, y=64, z=-340) if with_coords else None,
            server_version="Forge 1.20.1",
        ),
    )


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        pytest.param(
            "Ping @everyone and @org/admins please",
            "Ping @\u200beveryone and @\u200borg/admins please",
            id="mentions",
        ),
        pytest.param(
            r"\@org/team and _@org/team_ and `hi @org/team",
            "\\@\u200borg/team and _@\u200borg/team_ and `hi @\u200borg/team",
            id="mention-bypasses-neutralized",
        ),
        pytest.param("Entity &#64;org/team", "Entity &amp;#64;org/team", id="html-entity-mention-escaped"),
        pytest.param("email user@example.com stays intact", "email user@example.com stays intact", id="email-ignored"),
        pytest.param("code ```bash\nrm -rf``` fence", "code '''bash\nrm -rf''' fence", id="backtick-fence-neutralized"),
        pytest.param("code ~~~python\npass~~~ fence", "code '''python\npass''' fence", id="tilde-fence-neutralized"),
        pytest.param("quad ````fence```` here", "quad '''fence''' here", id="quad-backtick-neutralized"),
        pytest.param(
            "<!-- hide table --> <img src=x>",
            "&lt;!-- hide table --&gt; &lt;img src=x&gt;",
            id="raw-html-escaped",
        ),
        pytest.param(
            "![pic](https://evil.example/a.png) and [Waystones] works",
            "!\u200b[pic](https://evil.example/a.png) and [Waystones] works",
            id="image-defanged-normal-brackets-kept",
        ),
    ],
)
def test_sanitize_github_text(raw_text: str, expected: str) -> None:
    actual = sanitize_github_text(raw_text)

    assert actual == expected, f"sanitize_github_text({raw_text!r}) -> {actual!r}, expected {expected!r}"


@pytest.mark.parametrize(
    ("raw_text", "expected"),
    [
        pytest.param("§c§l[ADMIN] §rFake message§", "[ADMIN] Fake message", id="strips-section-codes"),
        pytest.param("Line1\n  Line2\x07\u202e!", "Line1 Line2!", id="strips-controls-bidi-and-collapses"),
        pytest.param("§c   ", "", id="only-codes-becomes-empty"),
    ],
)
def test_sanitize_minecraft_text(raw_text: str, expected: str) -> None:
    actual = sanitize_minecraft_text(raw_text)

    assert actual == expected, f"sanitize_minecraft_text({raw_text!r}) -> {actual!r}, expected {expected!r}"


@pytest.mark.parametrize(
    ("raw_title", "fallback", "expected"),
    [
        pytest.param("Waystone\nbug @admin & <tag>", "fallback", "Waystone bug @admin & <tag>", id="plain-text-title"),
        pytest.param("§cWaystone\nbug", "fallback", "Waystone bug", id="strips-section-codes-in-title"),
        pytest.param("   ", "Fallback issue title", "Fallback issue title", id="uses-fallback-when-blank"),
        pytest.param("   ", "§c   ", "Player Issue Report", id="uses-default-when-both-blank"),
        pytest.param("x" * 150, "fallback", "x" * 117 + "...", id="truncates-to-120"),
    ],
)
def test_sanitize_title(raw_title: str, fallback: str, expected: str) -> None:
    actual = sanitize_title(raw_title, fallback=fallback)

    assert actual == expected, f"sanitize_title({raw_title!r}) -> {actual!r}, expected {expected!r}"


@pytest.mark.parametrize(
    ("raw_labels", "category_hint", "expected"),
    [
        pytest.param(
            ["bug", "mod-conflict"],
            "bug",
            ["bug", "mod-conflict", "player-report"],
            id="appends-player-report",
        ),
        pytest.param(["BUG", "unknown-label", "bug"], None, ["bug", "player-report"], id="filters-and-dedupes"),
        pytest.param(
            ["performance"],
            "enhancement",
            ["performance", "enhancement", "player-report"],
            id="uses-category-hint",
        ),
        pytest.param(["bug"], "enhancement", ["bug", "player-report"], id="keeps-explicit-primary-label"),
        pytest.param(
            ["bug", "enhancement"],
            None,
            ["bug", "player-report"],
            id="keeps-first-primary-bug",
        ),
        pytest.param(
            ["enhancement", "bug"],
            None,
            ["enhancement", "player-report"],
            id="keeps-first-primary-enhancement",
        ),
    ],
)
def test_normalize_labels(
    raw_labels: list[str],
    category_hint: IssueCategory | None,
    expected: list[str],
) -> None:
    actual = normalize_labels(raw_labels, category_hint=category_hint)

    assert actual == expected, (
        f"normalize_labels({raw_labels!r}, {category_hint!r}) -> {actual!r}, expected {expected!r}"
    )


def test_render_new_issue_body_omits_coords_and_uuid_by_default() -> None:
    request = _sample_request(with_coords=True)
    decision = IssueTriageDecision(
        decision="CREATE_NEW",
        formatted_title="Waystone teleport places player underground",
        summary="Warp stone teleports players into solid blocks in Twilight Forest.",
        details=["Occurs in Twilight Forest firefly forest biome.", "Causes suffocation damage."],
        labels=["bug", "player-report"],
    )

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert "## Summary" in body, f"Missing Summary section:\n{body}"
    assert "## Server & Player Data" in body, f"Missing Server & Player Data table:\n{body}"
    assert "@\u200beveryone" in body, f"Expected @everyone mention neutralized in body:\n{body}"
    assert "Coordinates" not in body, f"Coordinates must be omitted when include_coords=False:\n{body}"
    assert request.player_uuid not in body, f"player_uuid must never appear in GitHub body:\n{body}"
    assert "| **Reported At (UTC)** | `2026-12-05T12:30:00Z` |" in body


def test_render_new_issue_body_falls_back_to_raw_message_when_summary_blank() -> None:
    request = _sample_request(with_coords=False)
    decision = IssueTriageDecision(
        decision="CREATE_NEW",
        summary="   \n\t  ",
        details=["Occurs in firefly forest."],
        labels=["bug", "player-report"],
    )

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert "## Summary\nwaystone in twilight forest teleports me under ground @\u200beveryone" in body, (
        f"Expected whitespace summary to fall back to raw_message:\n{body}"
    )


def test_render_new_issue_body_normalizes_bulleted_multiline_and_blank_details() -> None:
    request = _sample_request(with_coords=False)
    decision = IssueTriageDecision(
        decision="CREATE_NEW",
        summary="Test summary.",
        details=["- First line\n  second line", "* Bullet two", "   "],
        labels=["bug", "player-report"],
    )

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert "- First line second line\n- Bullet two" in body, (
        f"Expected bulleted/multiline details normalized cleanly:\n{body}"
    )
    assert "- - " not in body, f"Double bullet must never appear:\n{body}"


@pytest.mark.parametrize(
    ("health", "expected_hp"),
    [
        pytest.param(14.0, "`14 HP`", id="whole-number"),
        pytest.param(13.666667, "`13.7 HP`", id="repeating-float-rounded"),
        pytest.param(1000000.0, "`1000000 HP`", id="large-float-no-scientific-notation"),
    ],
)
def test_render_new_issue_body_formats_health_cleanly(health: float, expected_hp: str) -> None:
    request = _sample_request(with_coords=False)
    request = request.model_copy(update={"context": request.context.model_copy(update={"health": health})})
    decision = IssueTriageDecision(decision="CREATE_NEW", summary="Test summary.")

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert f"| **Health / Mode** | {expected_hp} / `survival` |" in body, (
        f"Expected formatted health {expected_hp} in body:\n{body}"
    )


def test_render_new_issue_body_derives_category_from_first_primary_label() -> None:
    request = _sample_request(with_coords=False)
    decision = IssueTriageDecision(decision="CREATE_NEW", summary="Test summary.")

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "enhancement", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert "| **Category** | `bug` |" in body, f"Category should follow primary label order:\n{body}"


@pytest.mark.parametrize(
    ("player_name", "held_item", "biome", "expected_row"),
    [
        pytest.param(
            "@admin",
            "waystones:warp_stone",
            "twilightforest:firefly_forest",
            "| **Reporter** | `@admin` |",
            id="at-mention-not-over-escaped-in-cell",
        ),
        pytest.param(
            "Wakaria",
            "   ",
            "twilightforest:firefly_forest",
            "| **Held Item** | `unknown` |",
            id="blank-cell-falls-back-to-unknown",
        ),
        pytest.param(
            "Wakaria",
            "waystones:warp_stone",
            "a|b`c",
            "| **Biome** | `a\\|b'c` |",
            id="pipe-and-backtick-escaped-in-cell",
        ),
    ],
)
def test_render_new_issue_body_escapes_and_normalizes_table_cells(
    player_name: str,
    held_item: str,
    biome: str,
    expected_row: str,
) -> None:
    request = _sample_request(with_coords=False)
    request = request.model_copy(
        update={
            "player_name": player_name,
            "context": request.context.model_copy(update={"held_item": held_item, "biome": biome}),
        }
    )
    decision = IssueTriageDecision(decision="CREATE_NEW", summary="Test summary.")

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert expected_row in body, f"Expected {expected_row!r} in body:\n{body}"


def test_render_new_issue_body_quotes_every_line_of_multiline_raw_message() -> None:
    request = _sample_request(with_coords=False).model_copy(
        update={"raw_message": "First line of report\n## Forged Heading\nThird line"}
    )
    decision = IssueTriageDecision(decision="CREATE_NEW", summary="Test summary.")

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=False,
        reported_at=FIXED_AT,
    )

    assert "> First line of report\n> ## Forged Heading\n> Third line" in body, (
        f"Every line of raw_message must remain inside blockquote:\n{body}"
    )


def test_render_new_issue_body_includes_coords_when_enabled() -> None:
    request = _sample_request(with_coords=True)
    decision = IssueTriageDecision(decision="CREATE_NEW", summary="Test summary.")

    body = render_new_issue_body(
        request,
        decision,
        labels=["bug", "player-report"],
        include_coords=True,
        reported_at=FIXED_AT,
    )

    assert "| **Coordinates** | `120, 64, -340` |" in body, f"Expected Coordinates row in body:\n{body}"


def test_render_duplicate_comment_formats_compact_server_data_table() -> None:
    request = _sample_request(with_coords=True)

    comment = render_duplicate_comment(request, include_coords=False, reported_at=FIXED_AT)

    assert comment.startswith("### Additional Occurrence (`Wakaria`)"), f"Unexpected comment header:\n{comment}"
    assert "@\u200beveryone" in comment
    assert "Coordinates" not in comment
    assert "| `twilightforest:twilight_forest` | `twilightforest:firefly_forest` |" in comment


@pytest.mark.parametrize(
    ("with_coords", "expected_header", "expected_values"),
    [
        pytest.param(
            True,
            "| Dimension | Biome | Coordinates | Held Item | Server Version | Reported At (UTC) |",
            "| `twilightforest:twilight_forest` | `twilightforest:firefly_forest` | `120, 64, -340` |",
            id="coords-present",
        ),
        pytest.param(
            False,
            "| Dimension | Biome | Held Item | Server Version | Reported At (UTC) |",
            "| `twilightforest:twilight_forest` | `twilightforest:firefly_forest` | `waystones:warp_stone` |",
            id="coords-missing-on-request",
        ),
    ],
)
def test_render_duplicate_comment_includes_coords_column_only_when_enabled_and_present(
    with_coords: bool,
    expected_header: str,
    expected_values: str,
) -> None:
    request = _sample_request(with_coords=with_coords)

    comment = render_duplicate_comment(request, include_coords=True, reported_at=FIXED_AT)

    assert expected_header in comment, f"Unexpected duplicate comment table header:\n{comment}"
    assert expected_values in comment, f"Unexpected duplicate comment table values:\n{comment}"


def test_build_live_status_summary_ignores_bot_occurrence_comments_and_includes_maintainer_update() -> None:
    live = LiveGitHubIssue(
        issue_number=14,
        title="Waystone bug",
        body="Body",
        state="open",
        state_reason=None,
        labels=("bug", "in-progress"),
        html_url="https://github.com/org/repo/issues/14",
        updated_at="2026-12-05T10:00:00Z",
        recent_comments=(
            GitHubComment(author="admin", body="Fix scheduled for next restart.", created_at="2026-12-05T09:00:00Z"),
            GitHubComment(
                author="bot",
                body="### Additional Occurrence (`Alex`)\n> same",
                created_at="2026-12-05T10:00:00Z",
            ),
        ),
    )

    summary = build_live_status_summary(live)

    assert summary == "Open (in-progress) — Latest update (admin): Fix scheduled for next restart.", (
        f"Unexpected live status summary: {summary!r}"
    )


def test_build_live_status_summary_skips_blank_trailing_comment_and_strips_minecraft_codes() -> None:
    live = LiveGitHubIssue(
        issue_number=14,
        title="Waystone bug",
        body="Body",
        state="open",
        state_reason=None,
        labels=("bug",),
        html_url="https://github.com/org/repo/issues/14",
        updated_at="2026-12-05T10:00:00Z",
        recent_comments=(
            GitHubComment(
                author="admin",
                body="§c§lPatched\u202e in 1.2.3",
                created_at="2026-12-05T09:00:00Z",
            ),
            GitHubComment(author="someone", body="   \n\t  ", created_at="2026-12-05T10:00:00Z"),
        ),
    )

    summary = build_live_status_summary(live)

    assert summary == "Open — Latest update (admin): Patched in 1.2.3", (
        f"Blank trailing comment must not shadow maintainer update, got {summary!r}"
    )


@pytest.mark.parametrize(
    ("state_reason", "expected"),
    [
        pytest.param("completed", "Closed (completed)", id="completed"),
        pytest.param("not_planned", "Closed (not planned)", id="not-planned"),
        pytest.param("duplicate", "Closed (duplicate)", id="duplicate"),
        pytest.param(None, "Closed", id="none-reason"),
        pytest.param("reopened", "Closed", id="unmapped-reason"),
    ],
)
def test_build_live_status_summary_formats_closed_reasons(state_reason: str | None, expected: str) -> None:
    live = LiveGitHubIssue(
        issue_number=14,
        title="Waystone bug",
        body="Body",
        state="closed",
        state_reason=state_reason,
        labels=("bug",),
        html_url="https://github.com/org/repo/issues/14",
        updated_at="2026-12-05T10:00:00Z",
    )

    summary = build_live_status_summary(live)

    assert summary == expected, f"Expected {expected!r}, got {summary!r}"
