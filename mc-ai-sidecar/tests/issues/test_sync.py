"""Direct unit tests for IssueSyncService (ETag incremental polling) and IssueSyncScheduler."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime

import httpx
import pytest

from mc_ai_sidecar.db import SidecarDatabase, SyncState
from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingVector
from mc_ai_sidecar.issues import sync as sync_module
from mc_ai_sidecar.issues.github_client import GitHubClientError
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.issues.sync import GITHUB_ISSUES_SYNC_KEY, IssueSyncScheduler, IssueSyncService
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, DeterministicConceptEmbedder
from tests.issues.conftest import GitHubClientFactory

FIXED_SYNC_TIME = datetime(2026, 12, 5, 14, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_sync_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module, "_utc_now", lambda: FIXED_SYNC_TIME)


class _FailingEmbedder:
    """EmbeddingProvider that always raises to exercise sync error handling."""

    @property
    def dimensions(self) -> int:
        return DEFAULT_CONCEPT_DIMENSIONS

    async def embed_query(self, text: str) -> EmbeddingVector:
        raise RuntimeError("embedder down")

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        raise RuntimeError("embedder down")


def _gh_issue(number: int) -> dict[str, object]:
    return {
        "number": number,
        "title": f"Waystone bug #{number}",
        "body": "Teleport places player underground.",
        "state": "open",
        "state_reason": None,
        "labels": [{"name": "bug"}],
        "html_url": f"https://github.com/org/repo/issues/{number}",
        "updated_at": "2026-12-05T13:00:00Z",
    }


async def test_sync_once_skips_when_github_client_unconfigured(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(lambda req: httpx.Response(500), token="", repo="")
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )

    result = await service.sync_once()

    assert result.status == "skipped", f"Expected status='skipped', got {result}"
    assert result.fetched_count == 0
    assert result.embedded_count == 0


async def test_sync_once_initial_sync_upserts_issues_and_persists_cursor(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(
        lambda req: httpx.Response(200, json=[_gh_issue(14), _gh_issue(21)], headers={"ETag": 'W/"v1"'})
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )

    result = await service.sync_once()

    assert result.status == "synced", f"Expected status='synced', got {result}"
    assert result.fetched_count == 2
    assert result.embedded_count == 2
    assert initialized_db.count_indexed_issues() == 2
    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) == SyncState(
        key=GITHUB_ISSUES_SYNC_KEY,
        etag='W/"v1"',
        last_synced_at="2026-12-05T14:00:00Z",
    )


async def test_sync_once_incremental_sends_etag_and_preserves_cursor_on_304(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    initialized_db.set_sync_state(
        GITHUB_ISSUES_SYNC_KEY,
        etag='W/"v1"',
        last_synced_at="2026-12-05T13:45:00Z",
    )
    captured_since: list[str | None] = []
    captured_etag: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_since.append(request.url.params.get("since"))
        captured_etag.append(request.headers.get("if-none-match"))
        return httpx.Response(304)

    github = make_github_client(handler)
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )

    result = await service.sync_once()

    assert result.status == "not_modified", f"Expected status='not_modified' on 304, got {result}"
    assert captured_since == ["2026-12-05T13:45:00Z"], f"Expected saved since param, got {captured_since}"
    assert captured_etag == ['W/"v1"'], f"Expected saved ETag header, got {captured_etag}"
    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) == SyncState(
        key=GITHUB_ISSUES_SYNC_KEY,
        etag='W/"v1"',
        last_synced_at="2026-12-05T13:45:00Z",
    )


async def test_sync_once_full_ignores_stored_etag_and_since(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    initialized_db.set_sync_state(
        GITHUB_ISSUES_SYNC_KEY,
        etag='W/"old"',
        last_synced_at="2026-12-05T13:45:00Z",
    )
    captured_since: list[str | None] = []
    captured_etag: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_since.append(request.url.params.get("since"))
        captured_etag.append(request.headers.get("if-none-match"))
        return httpx.Response(200, json=[_gh_issue(14)], headers={"ETag": 'W/"fresh"'})

    github = make_github_client(handler)
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )

    result = await service.sync_once(full=True)

    assert result.status == "synced"
    assert captured_since == [None], f"full=True must omit since param, got {captured_since}"
    assert captured_etag == [None], f"full=True must omit If-None-Match header, got {captured_etag}"
    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) == SyncState(
        key=GITHUB_ISSUES_SYNC_KEY,
        etag='W/"fresh"',
        last_synced_at="2026-12-05T14:00:00Z",
    )


@pytest.mark.parametrize(
    ("status_code", "use_failing_embedder", "expected_error"),
    [
        pytest.param(503, False, GitHubClientError, id="github-failure"),
        pytest.param(200, True, RuntimeError, id="embedder-failure"),
    ],
)
async def test_sync_once_preserves_previous_cursor_on_failure(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    status_code: int,
    use_failing_embedder: bool,
    expected_error: type[Exception],
) -> None:
    prior_state = SyncState(
        key=GITHUB_ISSUES_SYNC_KEY,
        etag='W/"prev"',
        last_synced_at="2026-12-05T13:45:00Z",
    )
    initialized_db.set_sync_state(prior_state.key, etag=prior_state.etag, last_synced_at=prior_state.last_synced_at)

    def handler(request: httpx.Request) -> httpx.Response:
        if status_code != 200:
            return httpx.Response(status_code, text="github down")
        return httpx.Response(200, json=[_gh_issue(14)], headers={"ETag": 'W/"never-save"'})

    github = make_github_client(handler)
    embedder = _FailingEmbedder() if use_failing_embedder else concept_embedder
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, embedder),
        github_client=github,
    )

    with pytest.raises(expected_error):
        await service.sync_once()

    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) == prior_state, (
        "Failed sync must not advance or overwrite prior SyncState cursor"
    )


async def test_sync_once_serializes_concurrent_calls_via_lock(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    first_entered = asyncio.Event()
    release_first = asyncio.Event()
    in_flight = 0
    max_in_flight = 0
    seen_etags: list[str | None] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        etag = request.headers.get("if-none-match")
        seen_etags.append(etag)
        try:
            if len(seen_etags) == 1:
                first_entered.set()
                await release_first.wait()
                return httpx.Response(200, json=[_gh_issue(14)], headers={"ETag": 'W/"v1"'})
            return httpx.Response(304)
        finally:
            in_flight -= 1

    github = make_github_client(handler)
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )

    first_task = asyncio.create_task(service.sync_once())
    await first_entered.wait()
    second_task = asyncio.create_task(service.sync_once())
    await asyncio.sleep(0)
    release_first.set()

    first_res, second_res = await asyncio.gather(first_task, second_task)

    assert max_in_flight == 1, (
        f"Expected sync_once lock to serialize concurrent syncs, saw max_in_flight={max_in_flight}"
    )
    assert seen_etags == [None, 'W/"v1"'], f"Second sync should see persisted ETag from first sync, got {seen_etags}"
    assert first_res.status == "synced"
    assert second_res.status == "not_modified"


async def test_sync_scheduler_start_sets_running_state(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(lambda req: httpx.Response(200, json=[]))
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15)
    try:
        scheduler.start()
        assert scheduler.is_running is True, "Expected scheduler running after start()"
    finally:
        scheduler.shutdown()


async def test_sync_scheduler_shutdown_stops_running_scheduler(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    github = make_github_client(lambda req: httpx.Response(200, json=[]))
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15)
    scheduler.start()

    scheduler.shutdown()

    assert scheduler.is_running is False, "Expected scheduler stopped after shutdown()"


@pytest.mark.parametrize(
    ("status_code", "use_failing_embedder"),
    [
        pytest.param(503, False, id="absorbs-github-error"),
        pytest.param(200, True, id="absorbs-unexpected-error"),
    ],
)
async def test_sync_scheduler_periodic_job_absorbs_errors(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    status_code: int,
    use_failing_embedder: bool,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if status_code != 200:
            return httpx.Response(status_code, text="github down")
        return httpx.Response(200, json=[_gh_issue(14)], headers={"ETag": 'W/"v1"'})

    github = make_github_client(handler)
    embedder = _FailingEmbedder() if use_failing_embedder else concept_embedder
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15)

    await scheduler._run_periodic_job()

    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) is None


@pytest.mark.parametrize("status_code", [200, 503], ids=["after-sync-success", "after-sync-failure"])
async def test_sync_scheduler_periodic_job_invokes_on_maintenance(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
    status_code: int,
) -> None:
    maintenance_calls = 0

    def run_maintenance() -> int:
        nonlocal maintenance_calls
        maintenance_calls += 1
        return 3

    def handler(request: httpx.Request) -> httpx.Response:
        if status_code != 200:
            return httpx.Response(status_code, text="github down")
        return httpx.Response(200, json=[], headers={"ETag": 'W/"v1"'})

    github = make_github_client(handler)
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15, on_maintenance=run_maintenance)

    await scheduler._run_periodic_job()

    assert maintenance_calls == 1


async def test_sync_scheduler_periodic_job_absorbs_on_maintenance_exception(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    make_github_client: GitHubClientFactory,
) -> None:
    def failing_maintenance() -> int:
        raise RuntimeError("maintenance failed")

    github = make_github_client(lambda req: httpx.Response(200, json=[], headers={"ETag": 'W/"v1"'}))
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15, on_maintenance=failing_maintenance)

    await scheduler._run_periodic_job()

    assert initialized_db.get_sync_state(GITHUB_ISSUES_SYNC_KEY) is not None
