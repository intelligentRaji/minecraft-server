"""FastAPI application factory and lifespan wiring for mc-ai-sidecar."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingProvider, FastEmbedProvider
from mc_ai_sidecar.issues.agent import AdkIssueReporterAgent, IssueTriager
from mc_ai_sidecar.issues.github_auth import GitHubAppTokenProvider
from mc_ai_sidecar.issues.github_client import GitHubClientError, GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.issues.service import IssueReportService
from mc_ai_sidecar.issues.sync import IssueSyncScheduler, IssueSyncService
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from mc_ai_sidecar.routes import health, v1

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize storage, run startup sync + scheduler, and clean up all resources on shutdown."""
    settings: SidecarSettings = fastapi_app.state.settings
    db: SidecarDatabase = fastapi_app.state.db
    github_client: GitHubIssuesClient = fastapi_app.state.github_client
    sync_service: IssueSyncService = fastapi_app.state.issue_sync_service
    sync_scheduler: IssueSyncScheduler = fastapi_app.state.issue_sync_scheduler

    db.initialize()
    try:
        if settings.issue_enable_background_sync and github_client.is_configured:
            try:
                await sync_service.sync_once(full=False)
            except GitHubClientError as err:
                logger.warning("Startup GitHub issue sync failed (continuing boot): %s", err)
            sync_scheduler.start()
        yield
    finally:
        sync_scheduler.shutdown()
        await github_client.aclose()
        db.close()


def create_app(
    settings: SidecarSettings | None = None,
    *,
    embedder: EmbeddingProvider | None = None,
    github_client: GitHubIssuesClient | None = None,
    triager: IssueTriager | None = None,
) -> FastAPI:
    """Create a configured mc-ai-sidecar FastAPI instance."""
    resolved_settings = settings or SidecarSettings()
    resolved_embedder = embedder or FastEmbedProvider(
        model_name=resolved_settings.embedding_model,
        dimensions=resolved_settings.embedding_dimensions,
        cache_dir=resolved_settings.fastembed_cache_path,
    )
    resolved_github = github_client or GitHubIssuesClient(
        token_provider=GitHubAppTokenProvider(
            app_id=resolved_settings.github_app_id,
            installation_id=resolved_settings.github_app_installation_id,
            private_key_path=resolved_settings.github_app_private_key_path,
            repo=resolved_settings.github_repo,
            api_base_url=resolved_settings.github_api_base_url,
        ),
        repo=resolved_settings.github_repo,
        api_base_url=resolved_settings.github_api_base_url,
    )
    resolved_triager = triager or AdkIssueReporterAgent(
        model_name=resolved_settings.gemini_model,
        api_key=resolved_settings.gemini_api_key,
    )

    db = SidecarDatabase(
        resolved_settings.sidecar_db_path,
        embedding_dimensions=resolved_settings.embedding_dimensions,
    )
    rate_limiter = SidecarRateLimiter(
        db=db,
        cooldown_seconds=resolved_settings.issue_cooldown_seconds,
        daily_limit=resolved_settings.issue_daily_limit,
        global_hourly_limit=resolved_settings.issue_global_hourly_limit,
        daily_request_limit=resolved_settings.issue_daily_request_limit,
        global_hourly_request_limit=resolved_settings.issue_global_hourly_request_limit,
        global_daily_request_limit=resolved_settings.issue_global_daily_request_limit,
    )
    issue_index = HybridIssueIndex(db, resolved_embedder)
    issue_sync_service = IssueSyncService(db=db, index=issue_index, github_client=resolved_github)
    issue_sync_scheduler = IssueSyncScheduler(
        sync_service=issue_sync_service,
        interval_minutes=resolved_settings.issue_sync_interval_minutes,
        on_maintenance=rate_limiter.prune_expired,
    )
    issue_report_service = IssueReportService(
        index=issue_index,
        github_client=resolved_github,
        triager=resolved_triager,
        rate_limiter=rate_limiter,
        search_top_k=resolved_settings.issue_search_top_k,
        closed_window_days=resolved_settings.issue_closed_window_days,
        include_coords=resolved_settings.issue_include_coords,
        comment_on_duplicate=resolved_settings.issue_comment_on_duplicate,
        db=db,
        max_duplicate_comments_per_issue=resolved_settings.issue_max_duplicate_comments_per_issue,
        repeat_cache_ttl_seconds=resolved_settings.issue_repeat_cache_ttl_seconds,
        repeat_cache_max_entries=resolved_settings.issue_repeat_cache_max_entries,
        fast_duplicate_max_distance=resolved_settings.issue_fast_duplicate_max_distance,
    )

    fastapi_app = FastAPI(title="Minecraft AI Sidecar", version="0.1.0", lifespan=lifespan)
    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.db = db
    fastapi_app.state.embedder = resolved_embedder
    fastapi_app.state.github_client = resolved_github
    fastapi_app.state.triager = resolved_triager
    fastapi_app.state.rate_limiter = rate_limiter
    fastapi_app.state.issue_index = issue_index
    fastapi_app.state.issue_sync_service = issue_sync_service
    fastapi_app.state.issue_sync_scheduler = issue_sync_scheduler
    fastapi_app.state.issue_report_service = issue_report_service

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(v1.router)

    return fastapi_app
