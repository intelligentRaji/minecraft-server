"""Direct unit tests for IssueSyncService (ETag incremental polling) and IssueSyncScheduler."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from mc_ai_sidecar.db import SidecarDatabase, SyncState
from mc_ai_sidecar.issues import sync as sync_module
from mc_ai_sidecar.issues.github_client import GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.issues.sync import GITHUB_ISSUES_SYNC_KEY, IssueSyncScheduler, IssueSyncService
from tests.fakes import DeterministicConceptEmbedder

FIXED_SYNC_TIME = datetime(2026, 12, 5, 14, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_sync_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module, "_utc_now", lambda: FIXED_SYNC_TIME)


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
) -> None:
    github = GitHubIssuesClient(
        token="",
        repo="",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(500)),
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    try:
        result = await service.sync_once()
    finally:
        await github.aclose()

    assert result.status == "skipped", f"Expected status='skipped', got {result}"
    assert result.fetched_count == 0
    assert result.embedded_count == 0


async def test_sync_once_initial_sync_upserts_issues_and_persists_cursor(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json=[_gh_issue(14), _gh_issue(21)], headers={"ETag": 'W/"v1"'})
        ),
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    try:
        result = await service.sync_once()
    finally:
        await github.aclose()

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

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    try:
        result = await service.sync_once()
    finally:
        await github.aclose()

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

    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    try:
        result = await service.sync_once(full=True)
    finally:
        await github.aclose()

    assert result.status == "synced"
    assert captured_since == [None], f"full=True must omit since param, got {captured_since}"
    assert captured_etag == [None], f"full=True must omit If-None-Match header, got {captured_etag}"


async def test_sync_scheduler_starts_shuts_down_and_absorbs_github_errors(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    github = GitHubIssuesClient(
        token="tok",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(503, text="github down")),
    )
    service = IssueSyncService(
        db=initialized_db,
        index=HybridIssueIndex(initialized_db, concept_embedder),
        github_client=github,
    )
    scheduler = IssueSyncScheduler(sync_service=service, interval_minutes=15)
    try:
        scheduler.start()
        assert scheduler.is_running is True, "Expected scheduler running after start()"
        await scheduler._run_periodic_job()
    finally:
        scheduler.shutdown()
        await github.aclose()

    assert scheduler.is_running is False, "Expected scheduler stopped after shutdown()"
