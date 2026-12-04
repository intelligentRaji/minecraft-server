"""FastAPI application factory and lifespan wiring for mc-ai-sidecar."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingProvider, FastEmbedProvider
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from mc_ai_sidecar.routes import health, v1


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize SQLite + sqlite-vec storage on startup and close cleanly on shutdown."""
    db: SidecarDatabase = fastapi_app.state.db
    db.initialize()
    try:
        yield
    finally:
        db.close()


def create_app(
    settings: SidecarSettings | None = None,
    *,
    embedder: EmbeddingProvider | None = None,
) -> FastAPI:
    """Create a configured mc-ai-sidecar FastAPI instance."""
    resolved_settings = settings or SidecarSettings()
    resolved_embedder = embedder or FastEmbedProvider(
        model_name=resolved_settings.embedding_model,
        dimensions=resolved_settings.embedding_dimensions,
        cache_dir=resolved_settings.fastembed_cache_path,
    )
    db = SidecarDatabase(
        resolved_settings.sidecar_db_path,
        embedding_dimensions=resolved_settings.embedding_dimensions,
    )
    rate_limiter = SidecarRateLimiter(
        cooldown_seconds=resolved_settings.issue_cooldown_seconds,
        daily_limit=resolved_settings.issue_daily_limit,
        global_hourly_limit=resolved_settings.issue_global_hourly_limit,
        max_players=resolved_settings.rate_limit_max_players,
    )
    issue_index = HybridIssueIndex(db, resolved_embedder)

    fastapi_app = FastAPI(title="Minecraft AI Sidecar", version="0.1.0", lifespan=lifespan)
    fastapi_app.state.settings = resolved_settings
    fastapi_app.state.db = db
    fastapi_app.state.embedder = resolved_embedder
    fastapi_app.state.rate_limiter = rate_limiter
    fastapi_app.state.issue_index = issue_index

    fastapi_app.include_router(health.router)
    fastapi_app.include_router(v1.router)

    return fastapi_app


app = create_app()
