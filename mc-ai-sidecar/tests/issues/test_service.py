"""Direct unit tests for IssueReportService orchestration across all triage and quota branches."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from datetime import UTC, datetime

import httpx
import pytest

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingVector
from mc_ai_sidecar.issues import service as service_module
from mc_ai_sidecar.issues.agent import IssueTriager
from mc_ai_sidecar.issues.github_client import GitHubClientError, GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex, IndexedIssue
from mc_ai_sidecar.issues.schemas import IssueCategory, IssueReportRequest, IssueTriageDecision, PlayerContext
from mc_ai_sidecar.issues.service import IssueReportService
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, DeterministicConceptEmbedder, FakeClock, StubTriager
from tests.issues.conftest import GitHubClientFactory

FIXED_NOW = datetime(2026, 12, 5, 14, 30, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_service_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(service_module, "_utc_now", lambda: FIXED_NOW)


class _FailingDocumentEmbedder:
    """EmbeddingProvider that succeeds on query search but fails on document write-through."""

    @property
    def dimensions(self) -> int:
        return DEFAULT_CONCEPT_DIMENSIONS

    async def embed_query(self, text: str) -> EmbeddingVector:
        return [1.0] + [0.0] * (DEFAULT_CONCEPT_DIMENSIONS - 1)

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        raise RuntimeError("embedding backend unavailable")


def _sample_request(
    *,
    player_uuid: str = "player-uuid-1",
    category_hint: IssueCategory | None = "bug",
    raw_message: str = "waystone teleports me underground in twilight forest",
) -> IssueReportRequest:
    return IssueReportRequest(
        player_uuid=player_uuid,
        player_name="Wakaria",
        category_hint=category_hint,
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


def _make_limiter(
    db: SidecarDatabase,
    *,
    cooldown_seconds: int = 0,
    daily_limit: int = 5,
    global_hourly_limit: int = 20,
    daily_request_limit: int = 10,
    clock: FakeClock | None = None,
) -> SidecarRateLimiter:
    return SidecarRateLimiter(
        db=db,
        cooldown_seconds=cooldown_seconds,
        daily_limit=daily_limit,
        global_hourly_limit=global_hourly_limit,
        daily_request_limit=daily_request_limit,
        timer=clock or FakeClock(),
    )


def _make_service(
    db: SidecarDatabase,
    embedder: DeterministicConceptEmbedder | _FailingDocumentEmbedder,
    *,
    github: GitHubIssuesClient,
    triager: IssueTriager,
    limiter: SidecarRateLimiter | None = None,
    index: HybridIssueIndex | None = None,
    comment_on_duplicate: bool = True,
    max_duplicate_comments_per_issue: int = 5,
    repeat_cache_ttl_seconds: int = 1800,
    fast_duplicate_max_distance: float = 0.0,
    clock: FakeClock | None = None,
) -> IssueReportService:
    resolved_clock = clock or FakeClock()
    return IssueReportService(
        index=index or HybridIssueIndex(db, embedder),
        github_client=github,
        triager=triager,
        rate_limiter=limiter or _make_limiter(db, cooldown_seconds=60, clock=resolved_clock),
        search_top_k=5,
        closed_window_days=30,
        include_coords=False,
        comment_on_duplicate=comment_on_duplicate,
        db=db,
        max_duplicate_comments_per_issue=max_duplicate_comments_per_issue,
        repeat_cache_ttl_seconds=repeat_cache_ttl_seconds,
        fast_duplicate_max_distance=fast_duplicate_max_distance,
        timer=resolved_clock,
    )


async def test_handle_report_creates_issue_writes_through_to_index_and_consumes_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    created_payloads: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/repos/org/repo/issues"
        created_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(201, json=_gh_issue_json(47))

    github = make_github_client(handler)
    limiter = _make_limiter(initialized_db, daily_limit=1)
    triager = StubTriager(
        IssueTriageDecision(
            decision="CREATE_NEW",
            formatted_title="Waystone teleport places player underground",
            summary="Warp stone causes suffocation in Twilight Forest.",
            details=["Triggered in firefly forest."],
            labels=["bug"],
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "created", f"Expected created outcome, got {response}"
    assert response.issue_number == 47
    assert response.url == "https://github.com/org/repo/issues/47"
    assert initialized_db.count_indexed_issues() == 1, "Newly created issue must be written through to local index"
    assert created_payloads[0]["labels"] == ["bug", "player-report"]
    assert "## Server & Player Data" in str(created_payloads[0]["body"])
    assert limiter.check_create_quota("player-uuid-1").allowed is False, "Created issue should consume daily quota"


async def test_handle_report_forwards_indexed_candidates_to_triager(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=14,
                title="Waystone teleport underground",
                body_summary="Twilight Forest warp stone suffocation.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/14",
                updated_at="2026-12-05T14:00:00Z",
            )
        ]
    )
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    await service.handle_report(_sample_request())

    assert len(triager.calls) == 1
    candidate_numbers = [hit.issue.issue_number for hit in triager.calls[0][1]]
    assert candidate_numbers == [14], f"Expected seeded issue #14 forwarded to triager, got {candidate_numbers}"


async def test_handle_report_survives_write_through_index_failure_after_create(
    initialized_db: SidecarDatabase,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(lambda req: httpx.Response(201, json=_gh_issue_json(47)))
    limiter = _make_limiter(initialized_db, daily_limit=1)
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Waystone bug"))
    service = _make_service(initialized_db, _FailingDocumentEmbedder(), github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "created", f"Post-create index failure must be non-fatal, got {response}"
    assert response.issue_number == 47
    assert initialized_db.count_indexed_issues() == 0
    assert limiter.check_create_quota("player-uuid-1").allowed is False, "Create quota must still be recorded"


async def test_handle_report_duplicate_verifies_live_status_posts_comment_and_preserves_create_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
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

    github = make_github_client(handler)
    limiter = _make_limiter(initialized_db, daily_limit=1)
    triager = StubTriager(
        IssueTriageDecision(
            decision="DUPLICATE_FOUND",
            duplicate_issue_number=14,
            duplicate_explanation="Already tracked in #14.",
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate", f"Expected duplicate outcome, got {response}"
    assert response.issue_number == 14
    assert response.issue_state == "open"
    assert response.status_summary == "Open (in-progress) — Latest update (admin): Fix coming next restart."
    assert initialized_db.count_indexed_issues() == 1, "Verified duplicate issue must be upserted into local index"
    assert len(posted_comments) == 1, f"Expected 1 duplicate comment posted, got {len(posted_comments)}"
    assert "### Additional Occurrence (`Wakaria`)" in posted_comments[0]
    assert limiter.check_create_quota("player-uuid-1").allowed is True, "Duplicate hit must not consume create quota"


async def test_handle_report_duplicate_does_not_comment_on_closed_issue(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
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

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, comment_on_duplicate=True)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate"
    assert response.issue_state == "closed"
    assert comment_post_count == 0, "Should not post Additional Occurrence comment on already-closed issue"


async def test_handle_report_duplicate_survives_comment_post_failure(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        return httpx.Response(500, text="comment endpoint failed")

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate", f"Comment failure must be non-fatal, got {response}"
    assert response.issue_number == 14
    assert initialized_db.has_player_commented_on_issue("player-uuid-1", 14) is False


async def test_handle_report_duplicate_sanitizes_inbound_live_issue_title(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            payload = _gh_issue_json(14, state="open")
            payload["title"] = "§c§l[SPOOF] §rWaystone\u202e bug"
            return httpx.Response(200, json=payload)
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(
        initialized_db, concept_embedder, github=github, triager=triager, comment_on_duplicate=False
    )

    response = await service.handle_report(_sample_request())

    assert response.title == "[SPOOF] Waystone bug", (
        f"Expected inbound live_issue.title sanitized for Minecraft chat, got {response.title!r}"
    )


async def test_handle_report_duplicate_skips_comment_when_comment_on_duplicate_disabled(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    post_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        if request.method == "POST":
            post_calls += 1
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(
        initialized_db, concept_embedder, github=github, triager=triager, comment_on_duplicate=False
    )

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate"
    assert post_calls == 0, f"Expected zero POST comment calls when comment_on_duplicate=False, got {post_calls}"


@pytest.mark.parametrize("missing_status", [404, 410], ids=["not-found-404", "deleted-410"])
async def test_handle_report_falls_back_to_create_new_and_prunes_index_when_duplicate_missing(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    missing_status: int,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=33,
                title="Deleted waystone issue",
                body_summary="Waystone drops player underground in twilight forest.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/33",
                updated_at="2026-06-01T10:00:00Z",
            )
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/33":
            return httpx.Response(missing_status, json={"message": "This issue was deleted"})
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues":
            return httpx.Response(201, json=_gh_issue_json(50))
        return httpx.Response(500)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=33))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "created", (
        f"HTTP {missing_status} on duplicate lookup should fall back to CREATE_NEW, got {response}"
    )
    assert response.issue_number == 50
    remaining_hits = await index.search("Deleted waystone issue", top_k=5)
    assert all(hit.issue.issue_number != 33 for hit in remaining_hits), (
        f"Deleted issue #33 should have been pruned from local index, got {remaining_hits}"
    )


async def test_handle_report_reraises_non_404_github_error_on_duplicate_lookup(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    post_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if request.method == "POST":
            post_calls += 1
        return httpx.Response(503, text="github unavailable")

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    with pytest.raises(GitHubClientError) as exc_info:
        await service.handle_report(_sample_request())

    assert exc_info.value.status_code == 503
    assert post_calls == 0, "Non-404 duplicate lookup error must NOT fall back to creating a new issue"
    assert "player-uuid-1" not in service._in_flight


async def test_handle_report_not_an_issue_skips_github_and_preserves_create_quota(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal github_calls
        github_calls += 1
        return httpx.Response(500)

    github = make_github_client(handler)
    limiter = _make_limiter(initialized_db, daily_limit=1)
    triager = StubTriager(
        IssueTriageDecision(
            decision="NOT_AN_ISSUE",
            player_guidance="Please use /issue only for server bugs or improvement ideas.",
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request(raw_message="how do I summon the twilight lich boss?"))

    assert response.outcome == "not_an_issue"
    assert response.message == "Please use /issue only for server bugs or improvement ideas."
    assert github_calls == 0, "NOT_AN_ISSUE must never call GitHub API"
    assert limiter.check_create_quota("player-uuid-1").allowed is True


async def test_handle_report_blocks_during_cooldown_before_calling_triager(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    limiter = _make_limiter(initialized_db, cooldown_seconds=60)
    limiter.record_request("player-uuid-1")
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "rate_limited", f"Expected cooldown rate_limited, got {response}"
    assert response.retry_after_seconds == 60
    assert triager.calls == [], "Cooldown check must short-circuit before calling ADK triager"


async def test_handle_report_blocks_create_new_when_daily_quota_exhausted(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    limiter = _make_limiter(initialized_db, daily_limit=1)
    limiter.record_created("player-uuid-1")
    github_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal github_calls
        github_calls += 1
        return httpx.Response(201, json=_gh_issue_json(99))

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="New bug"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "rate_limited", f"Expected quota rate_limited, got {response}"
    assert response.retry_after_seconds == 86400
    assert github_calls == 0, "Quota denial must not create a GitHub issue"


async def test_handle_report_blocks_before_triager_when_pre_ai_quota_exhausted(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    limiter = _make_limiter(initialized_db, daily_request_limit=1, clock=FakeClock(1000.0))
    limiter.record_ai_request("player-uuid-1")
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Should not run"))
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager, limiter=limiter)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "rate_limited"
    assert triager.calls == [], "Pre-AI request quota must block before calling ADK triager"


async def test_handle_report_rejects_concurrent_in_flight_request_for_same_player(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()

    class BlockingTriager:
        async def triage(self, request: IssueReportRequest, candidates: Sequence[object]) -> IssueTriageDecision:
            _ = (request, candidates)
            entered.set()
            await release.wait()
            return IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Not a bug.")

    github = make_github_client(lambda req: httpx.Response(500))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=BlockingTriager(),
        limiter=_make_limiter(initialized_db),
    )

    first_task = asyncio.create_task(service.handle_report(_sample_request(player_uuid="player-uuid-1")))
    await entered.wait()

    second_response = await service.handle_report(_sample_request(player_uuid="player-uuid-1"))
    release.set()
    first_response = await first_task

    assert second_response.outcome == "rate_limited"
    assert "still being processed" in second_response.message.lower()
    assert first_response.outcome == "not_an_issue"


async def test_handle_report_returns_cached_response_on_normalized_repeat_without_calling_triager(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    clock = FakeClock(1000.0)
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Gameplay question."))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db, clock=clock),
        repeat_cache_ttl_seconds=1800,
        clock=clock,
    )

    first = await service.handle_report(_sample_request(raw_message="How do I fight the Lich boss?"))
    second = await service.handle_report(_sample_request(raw_message="  how   do i fight the lich boss?  "))

    assert first == second
    assert len(triager.calls) == 1, "Normalized repeat submission must reuse cache with 0 extra Gemini calls"


async def test_handle_report_does_not_cache_rate_limited_create_response(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    clock = FakeClock(1000.0)
    limiter = _make_limiter(initialized_db, daily_limit=1, clock=clock)
    limiter.record_created("player-uuid-1")
    github = make_github_client(lambda req: httpx.Response(201, json=_gh_issue_json(60)))
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Fresh report"))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=limiter,
        repeat_cache_ttl_seconds=100_000,
        clock=clock,
    )

    denied = await service.handle_report(_sample_request(raw_message="same bug report text"))
    assert denied.outcome == "rate_limited"

    clock.advance(86401.0)
    allowed = await service.handle_report(_sample_request(raw_message="same bug report text"))

    assert allowed.outcome == "created"
    assert len(triager.calls) == 2


@pytest.mark.parametrize(
    ("second_player_uuid", "second_category_hint"),
    [
        pytest.param("player-uuid-2", "bug", id="isolated-by-player-uuid"),
        pytest.param("player-uuid-1", "enhancement", id="isolated-by-category-hint"),
    ],
)
async def test_handle_report_repeat_cache_isolates_player_and_category_hint(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    second_player_uuid: str,
    second_category_hint: IssueCategory | None,
) -> None:
    clock = FakeClock(1000.0)
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Not a bug."))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db, clock=clock),
        repeat_cache_ttl_seconds=1800,
        clock=clock,
    )

    await service.handle_report(
        _sample_request(player_uuid="player-uuid-1", category_hint="bug", raw_message="same repeated bug message")
    )
    await service.handle_report(
        _sample_request(
            player_uuid=second_player_uuid,
            category_hint=second_category_hint,
            raw_message="same repeated bug message",
        )
    )

    assert len(triager.calls) == 2


@pytest.mark.parametrize(
    ("ttl_seconds", "advance_seconds"),
    [
        pytest.param(0, 0.0, id="disabled-when-ttl-zero"),
        pytest.param(60, 61.0, id="expires-after-ttl"),
    ],
)
async def test_handle_report_repeat_cache_misses_when_disabled_or_expired(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    ttl_seconds: int,
    advance_seconds: float,
) -> None:
    clock = FakeClock(1000.0)
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Not a bug."))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db, clock=clock),
        repeat_cache_ttl_seconds=ttl_seconds,
        clock=clock,
    )

    await service.handle_report(_sample_request(raw_message="how do I craft a warp stone?"))
    clock.advance(advance_seconds)
    await service.handle_report(_sample_request(raw_message="how do I craft a warp stone?"))

    assert len(triager.calls) == 2


@pytest.mark.parametrize(
    ("prior_commenters", "request_player", "max_comments", "expected_posts"),
    [
        pytest.param(("player-1",), "player-1", 5, 0, id="skips-when-same-player-already-commented"),
        pytest.param(("player-1",), "player-2", 2, 1, id="posts-for-distinct-player-below-cap"),
        pytest.param(("player-1", "player-2"), "player-3", 2, 0, id="suppresses-when-per-issue-cap-reached"),
        pytest.param((), "player-1", 0, 0, id="disabled-when-max-comments-zero"),
    ],
)
async def test_handle_report_duplicate_comment_dedupe_and_cap(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    prior_commenters: tuple[str, ...],
    request_player: str,
    max_comments: int,
    expected_posts: int,
) -> None:
    for idx, prior_player in enumerate(prior_commenters):
        initialized_db.record_duplicate_comment(prior_player, 14, commented_at=1000.0 + idx)

    post_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues/14/comments":
            post_calls += 1
            return httpx.Response(201, json={"id": post_calls})
        return httpx.Response(404)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db),
        max_duplicate_comments_per_issue=max_comments,
        repeat_cache_ttl_seconds=0,
    )

    response = await service.handle_report(_sample_request(player_uuid=request_player))

    assert response.outcome == "duplicate"
    assert post_calls == expected_posts


async def test_handle_report_duplicate_survives_comment_record_db_failure(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    def _fail_record(player_uuid: str, issue_number: int, *, commented_at: float) -> None:
        _ = (player_uuid, issue_number, commented_at)
        raise RuntimeError("sqlite busy")

    monkeypatch.setattr(initialized_db, "record_duplicate_comment", _fail_record)
    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="DUPLICATE_FOUND", duplicate_issue_number=14))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db),
    )

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate"
    assert response.issue_number == 14


@pytest.mark.parametrize(
    ("issue_state", "query_text"),
    [
        pytest.param("closed", "waystone teleport twilight forest suffocation underground", id="skips-closed-issue"),
        pytest.param("open", "chunky world border tps lag spike server", id="skips-distant-open-issue"),
    ],
)
async def test_handle_report_fast_path_calls_triager_for_closed_or_distant_candidates(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    issue_state: str,
    query_text: str,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=14,
                title="Waystone teleport in Twilight Forest drops player underground",
                body_summary="Waystone teleport causes suffocation in twilight forest.",
                state=issue_state,
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/14",
                updated_at="2026-12-01T10:00:00Z",
            )
        ]
    )
    github = make_github_client(lambda req: httpx.Response(500))
    triager = StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE", player_guidance="Triager invoked."))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db),
        index=index,
        fast_duplicate_max_distance=0.08,
    )

    response = await service.handle_report(_sample_request(raw_message=query_text))

    assert response.outcome == "not_an_issue"
    assert len(triager.calls) == 1, f"Expected fast-path skipped for {issue_state!r} / {query_text!r}"


async def test_handle_report_fast_path_duplicate_skips_triager_for_close_open_match(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=14,
                title="Waystone teleport in Twilight Forest drops player underground",
                body_summary="Waystone teleport causes suffocation in twilight forest.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/14",
                updated_at="2026-12-01T10:00:00Z",
            )
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Should not be called"))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db),
        index=index,
        comment_on_duplicate=False,
        fast_duplicate_max_distance=0.08,
    )

    response = await service.handle_report(
        _sample_request(raw_message="waystone teleport twilight forest suffocation underground")
    )

    assert response.outcome == "duplicate"
    assert response.issue_number == 14
    assert triager.calls == [], "Close open vector match must bypass ADK triager (0 Gemini tokens)"


async def test_handle_report_fast_path_410_fallback_records_request_only_once(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    clock = FakeClock(1000.0)
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=33,
                title="Waystone teleport in Twilight Forest drops player underground",
                body_summary="Waystone teleport causes suffocation in twilight forest.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/33",
                updated_at="2026-12-01T10:00:00Z",
            )
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/33":
            return httpx.Response(410, json={"message": "This issue was deleted"})
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues":
            return httpx.Response(201, json=_gh_issue_json(50))
        return httpx.Response(500)

    github = make_github_client(handler)
    triager = StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Fresh issue"))
    service = _make_service(
        initialized_db,
        concept_embedder,
        github=github,
        triager=triager,
        limiter=_make_limiter(initialized_db, cooldown_seconds=60, clock=clock),
        index=index,
        fast_duplicate_max_distance=0.08,
        clock=clock,
    )

    response = await service.handle_report(
        _sample_request(raw_message="waystone teleport twilight forest suffocation underground")
    )

    assert response.outcome == "created"
    assert response.issue_number == 50
    assert len(triager.calls) == 1
    assert all(hit.issue.issue_number != 33 for hit in triager.calls[0][1])
    request_rows = initialized_db.list_player_usage_timestamps("player-uuid-1", "request", after=0.0)
    assert len(request_rows) == 1, f"Fast-path fallback must record cooldown event once, got {len(request_rows)}"


async def test_handle_report_not_an_issue_sanitizes_minecraft_formatting_in_guidance(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(lambda _: httpx.Response(500))
    triager = StubTriager(
        IssueTriageDecision(
            decision="NOT_AN_ISSUE",
            player_guidance="§cUse /issue only for bugs.\u202e\nCheck wiki.",
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    response = await service.handle_report(_sample_request(raw_message="how do I craft a portal?"))

    assert response.outcome == "not_an_issue"
    assert response.message == "Use /issue only for bugs. Check wiki.", (
        f"Expected § codes, BiDi overrides, and newlines stripped, got {response.message!r}"
    )


async def test_handle_report_duplicate_sanitizes_minecraft_formatting_in_explanation(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14":
            return httpx.Response(200, json=_gh_issue_json(14, state="open"))
        if request.method == "GET" and request.url.path == "/repos/org/repo/issues/14/comments":
            return httpx.Response(200, json=[])
        if request.method == "POST":
            return httpx.Response(201, json={"id": 1})
        return httpx.Response(404)

    github = make_github_client(handler)
    triager = StubTriager(
        IssueTriageDecision(
            decision="DUPLICATE_FOUND",
            duplicate_issue_number=14,
            duplicate_explanation="§4§lAlready tracked in #14.\u202e",
        )
    )
    service = _make_service(initialized_db, concept_embedder, github=github, triager=triager)

    response = await service.handle_report(_sample_request())

    assert response.outcome == "duplicate"
    assert response.message == "Already tracked in #14.", (
        f"Expected § codes and BiDi overrides stripped from explanation, got {response.message!r}"
    )
