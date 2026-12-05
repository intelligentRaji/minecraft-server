"""Direct unit tests for IssueReportService orchestration across all triage and quota branches."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues import service as service_module
from mc_ai_sidecar.issues.github_client import GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex, IssueSearchHits
from mc_ai_sidecar.issues.schemas import IssueReportRequest, IssueTriageDecision, PlayerContext
from mc_ai_sidecar.issues.service import IssueReportService
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from tests.fakes import DeterministicConceptEmbedder

FIXED_NOW = datetime(2026, 12, 5, 14, 30, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_service_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "_utc_now", lambda: FIXED_NOW)


class _StubTriager:
    def __init__(self, decision: IssueTriageDecision) -> None:
        self._decision = decision
        self.calls: list[tuple[IssueReportRequest, IssueSearchHits]] = []

    async def triage(self, request: IssueReportRequest, candidates: IssueSearchHits) -> IssueTriageDecision:
        self.calls.append((request, candidates))
        return self._decision


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now


def _sample_request(*, raw_message: str = "waystone teleports me underground in twilight forest") -> IssueReportRequest:
    return IssueReportRequest(
        player_uuid="player-uuid-1",
        player_name="Wakaria",
        category_hint="bug",
        raw_message=raw_message,
        context=PlayerContext(
            dimension="twilightforest:twilight_forest",
            biome="twilightforest:firefly_forest",
            held_item="waystones:warp_stone",
            health=14.0,
            game_mode="survival",
            server_version="Forge 1.20.1",
        ),
    )


def _gh_issue_json(number: int, *, state: str = "open") -> dict[str, object]:
    return {
        "number": number,
        "title": f"Waystone teleport underground #{number}",
        "body": "Body details.",
        "state": state,
        "state_reason": "completed" if state == "closed" else None,
        "labels": [{"name": "bug"}, {"name": "in-progress"}] if state == "open" else [{"name": "bug"}],
        "html_url": f"https://github.com/org/repo/issues/{number}",
        "updated_at": "2026-12-05T14:00:00Z",
    }


def _make_service(
    db: SidecarDatabase,
    embedder: DeterministicConceptEmbedder,
    *,
    github: GitHubIssuesClient,
    triager: _StubTriager,
    limiter: SidecarRateLimiter | None = None,
    comment_on_duplicate: bool = True,
) -> IssueReportService:
    return IssueReportService(
        index=HybridIssueIndex(db, embedder),
        github_client=github,
        triager=triager,
        rate_limiter=limiter
        or SidecarRateLimiter(
            cooldown_seconds=60,
            daily_limit=5,
            global_hourly_limit=20,
            max_players=100,
            timer=_FakeClock(),
        ),
        search_top_k=5,
        closed_window_days=30,
        include_coords=False,
        comment_on_duplicate=comment_on_duplicate,
    )


async def test_handle_report_creates_issue_writes_through_to_index_and_consumes_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    created_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/repos/org/repo/issues"
        created_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(201, json=_gh_issue_json(47))

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=1, global_hourly_limit=20, max_players=100, timer=_FakeClock()
    )
    triager = _StubTriager(
        IssueTriageDecision(
            decision="CREATE_NEW",
            formatted_title="Waystone teleport places player underground",
            summary="Warp stone causes suffocation in Twilight Forest.",
            details=["Triggered in firefly forest."],
            labels=["bug"],
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "created", f"Expected created outcome, got {response}"
    assert response.issue_number == 47
    assert response.url == "https://github.com/org/repo/issues/47"
    assert initialized_db.count_indexed_issues() == 1, "Newly created issue must be written through to local index"
    assert created_payloads[0]["labels"] == ["bug", "player-report"]
    assert "## Server & Player Data" in str(created_payloads[0]["body"])
    assert limiter.check_create_quota("player-uuid-1").allowed is False, "Created issue should consume daily quota"


async def test_handle_report_duplicate_verifies_live_status_posts_comment_and_preserves_create_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    posted_comments: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(
                200,
                json=[
                    {
                        "user": {"login": "admin"},
                        "body": "Fix coming next restart.",
                        "created_at": "2026-12-05T13:00:00Z",
                    }
                ],
            )
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues/14/comments":
            posted_comments.append(str(json.loads(request.content.decode("utf-8"))["body"]))
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=1, global_hourly_limit=20, max_players=100, timer=_FakeClock()
    )
    triager = _StubTriager(
        IssueTriageDecision(
            decision="DUPLICATE_FOUND",
            duplicate_issue_number=14,
            duplicate_explanation="Already tracked in #14.",
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "duplicate", f"Expected duplicate outcome, got {response}"
    assert response.issue_number == 14
    assert response.issue_state == "open"
    assert response.status_summary == "Open (in-progress) — Latest update (admin): Fix coming next restart."
    assert len(posted_comments) == 1, f"Expected 1 duplicate comment posted, got {len(posted_comments)}"
    assert "### Additional Occurrence (`Wakaria`)" in posted_comments[0]
    assert limiter.check_create_quota("player-uuid-1").allowed is True, "Duplicate hit must not consume create quota"


async def test_handle_report_duplicate_does_not_comment_on_closed_issue(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    comment_post_count = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal comment_post_count
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="closed"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        if request.method == "POST":
            comment_post_count += 1
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    triager = _StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, comment_on_duplicate=True)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "duplicate"
    assert response.issue_state == "closed"
    assert comment_post_count == 0, "Should not post Additional Occurrence comment on already-closed issue"


async def test_handle_report_duplicate_survives_comment_post_failure(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        return httpx.Response(500, text="comment endpoint failed")

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    triager = _StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "duplicate", f"Comment failure must be non-fatal, got {response}"
    assert response.issue_number == 14


async def test_handle_report_duplicate_sanitizes_inbound_live_issue_title_for_minecraft_chat(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            payload = _gh_issue_json(14, state="open")
            payload["title"] = "§c§l[SPOOF] §rWaystone\u202e bug"
            return httpx.Response(200, json=payload)
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    triager = _StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(
        initialized_db, concept_embedder, github=github, triager=triager, comment_on_duplicate=False
    )
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.title == "[SPOOF] Waystone bug", (
        f"Expected inbound live_issue.title sanitized for Minecraft chat, got {response.title!r}"
    )


async def test_handle_report_falls_back_to_create_new_when_duplicate_returns_404(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/999":
            return httpx.Response(404, text="not found")
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues":
            return httpx.Response(201, json=_gh_issue_json(50))
        return httpx.Response(500)

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    triager = _StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=999))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "created", f"404 on duplicate lookup should fall back to CREATE_NEW, got {response}"
    assert response.issue_number == 50


async def test_handle_report_not_an_issue_skips_github_and_preserves_create_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    github_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal github_calls
        github_calls += 1
        return httpx.Response(500)

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=1, global_hourly_limit=20, max_players=100, timer=_FakeClock()
    )
    triager = _StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Try /ask for boss help!"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)
    try:
        response = await service.handle_report(_sample_request(raw_message="how do I summon the twilight lich boss?"))
    finally:
        await github.aclose()

    assert response.outcome == "not_an_issue"
    assert response.message == "Try /ask for boss help!"
    assert github_calls == 0, "NOT_AN_ISSUE must never call GitHub API"
    assert limiter.check_create_quota("player-uuid-1").allowed is True


async def test_handle_report_blocks_during_cooldown_before_calling_triager(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    clock = _FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=60, daily_limit=5, global_hourly_limit=20, max_players=100, timer=clock
    )
    limiter.record_request("player-uuid-1")
    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(500)),
    )
    triager = _StubTriager(IssueTriageDecision(decision="CREATE_NEW"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "rate_limited", f"Expected cooldown rate_limited, got {response}"
    assert response.retry_after_seconds == 60
    assert triager.calls == [], "Cooldown check must short-circuit before calling ADK triager"


async def test_handle_report_blocks_create_new_when_daily_quota_exhausted(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    clock = _FakeClock()
    limiter = SidecarRateLimiter(
        cooldown_seconds=0, daily_limit=1, global_hourly_limit=20, max_players=100, timer=clock
    )
    limiter.record_created("player-uuid-1")
    github_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal github_calls
        github_calls += 1
        return httpx.Response(201, json=_gh_issue_json(99))

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    triager = _StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="New bug"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)
    try:
        response = await service.handle_report(_sample_request())
    finally:
        await github.aclose()

    assert response.outcome == "rate_limited", f"Expected quota rate_limited, got {response}"
    assert response.retry_after_seconds == 86400
    assert github_calls == 0, "Quota denial must not create a GitHub issue"
