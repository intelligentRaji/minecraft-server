"""Startup and periodic APScheduler ETag incremental sync for GitHub issues."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues.github_client import GitHubClientError, GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.issues.schemas import IssueSyncResponse

logger = logging.getLogger(__name__)

GITHUB_ISSUES_SYNC_KEY = "github_issues"
SYNC_JOB_ID = "github_issues_incremental_sync"


def _utc_now() -> datetime:
    return datetime.now(UTC)


class IssueSyncService:
    """Synchronizes GitHub repository issues into the local hybrid sqlite-vec/FTS5 index."""

    def __init__(
        self,
        *,
        db: SidecarDatabase,
        index: HybridIssueIndex,
        github_client: GitHubIssuesClient,
    ) -> None:
        self._db = db
        self._index = index
        self._github = github_client
        self._lock = asyncio.Lock()

    async def sync_once(self, *, full: bool = False) -> IssueSyncResponse:
        """Run one startup/full or incremental ETag sync, serialized by an asyncio.Lock."""
        if not self._github.is_configured:
            return IssueSyncResponse(status="skipped", fetched_count=0, embedded_count=0)

        async with self._lock:
            prev_state = None if full else self._db.get_sync_state(GITHUB_ISSUES_SYNC_KEY)
            sync_started_at = _utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")

            page = await self._github.fetch_issues(
                since=prev_state.last_synced_at if prev_state else None,
                etag=prev_state.etag if prev_state else None,
            )
            if page.not_modified:
                return IssueSyncResponse(status="not_modified", fetched_count=0, embedded_count=0)

            embedded = await self._index.upsert_issues(page.issues)
            self._db.set_sync_state(
                GITHUB_ISSUES_SYNC_KEY,
                etag=page.etag,
                last_synced_at=sync_started_at,
            )
            return IssueSyncResponse(
                status="synced",
                fetched_count=len(page.issues),
                embedded_count=embedded,
            )


class IssueSyncScheduler:
    """APScheduler wrapper polling GitHub issues incrementally at a configured interval."""

    def __init__(
        self,
        *,
        sync_service: IssueSyncService,
        interval_minutes: int,
        on_maintenance: Callable[[], int] | None = None,
    ) -> None:
        self._sync_service = sync_service
        self._interval_minutes = interval_minutes
        self._on_maintenance = on_maintenance
        self._scheduler: AsyncIOScheduler | None = None

    @property
    def is_running(self) -> bool:
        return self._scheduler is not None and bool(self._scheduler.running)

    async def _run_periodic_job(self) -> None:
        try:
            result = await self._sync_service.sync_once(full=False)
            logger.info(
                "Periodic GitHub issue sync finished: status=%s fetched=%d embedded=%d",
                result.status,
                result.fetched_count,
                result.embedded_count,
            )
        except GitHubClientError as err:
            logger.warning("Periodic GitHub issue sync failed: %s", err)
        except Exception:
            logger.exception("Unexpected error during periodic GitHub issue sync.")

        if self._on_maintenance is not None:
            try:
                pruned = self._on_maintenance()
                if pruned > 0:
                    logger.info("Pruned %d expired usage event(s).", pruned)
            except Exception:
                logger.exception("Unexpected error during periodic maintenance job.")

    def start(self) -> None:
        """Start the background AsyncIOScheduler if not already running."""
        if self._scheduler is not None:
            return
        scheduler = AsyncIOScheduler()
        scheduler.add_job(
            self._run_periodic_job,
            trigger=IntervalTrigger(minutes=self._interval_minutes),
            id=SYNC_JOB_ID,
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        self._scheduler = scheduler

    def shutdown(self) -> None:
        """Stop the background AsyncIOScheduler cleanly."""
        if self._scheduler is None:
            return
        self._scheduler.shutdown(wait=False)
        self._scheduler = None
