"""Integration wiring tests for FastAPI lifespan, /health, and protected /api/v1 routes."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.embeddings import FastEmbedProvider
from mc_ai_sidecar.issues.github_client import GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.main import create_app
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, StubEmbedder, StubGitHubTokenProvider


def _make_app(tmp_path: Path, *, token: str = "super-secret") -> FastAPI:
    settings = SidecarSettings(
        ai_sidecar_token=token,
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS,
    )
    return create_app(settings, embedder=StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS))


def test_health_route_reports_initialized_db(tmp_path: Path) -> None:
    app = _make_app(tmp_path)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200, f"GET /health failed ({response.status_code}): {response.text}"
    assert response.json() == {"status": "ok", "db_ready": True, "indexed_issues": 0}, (
        f"Unexpected GET /health payload: {response.text}"
    )


def test_lifespan_closes_database_on_shutdown(tmp_path: Path) -> None:
    app = _make_app(tmp_path)

    with TestClient(app):
        assert app.state.db.is_initialized is True, "Expected DB initialized during lifespan"

    assert app.state.db.is_initialized is False, "Expected lifespan shutdown to close SidecarDatabase"


async def test_create_app_wires_default_fastembed_provider_and_state(tmp_path: Path) -> None:
    settings = SidecarSettings(sidecar_db_path=tmp_path / "sidecar.db")

    app = create_app(settings)
    try:
        assert isinstance(app.state.embedder, FastEmbedProvider), (
            f"Expected default FastEmbedProvider, got {type(app.state.embedder)}"
        )
        assert isinstance(app.state.rate_limiter, SidecarRateLimiter)
        assert isinstance(app.state.issue_index, HybridIssueIndex)
    finally:
        await app.state.github_client.aclose()


def _make_sync_app(
    tmp_path: Path,
    *,
    response: httpx.Response,
    enable_background_sync: bool = True,
) -> FastAPI:
    settings = SidecarSettings(
        ai_sidecar_token="super-secret",
        github_repo="org/repo",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS,
        issue_enable_background_sync=enable_background_sync,
    )
    github = GitHubIssuesClient(
        token_provider=StubGitHubTokenProvider("ghs_test"),
        repo=settings.github_repo,
        api_base_url=settings.github_api_base_url,
        transport=httpx.MockTransport(lambda req: response),
    )
    return create_app(settings, embedder=StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS), github_client=github)


def _sample_issue_response() -> httpx.Response:
    return httpx.Response(
        200,
        json=[
            {
                "number": 14,
                "title": "Waystone bug",
                "body": "Underground teleport.",
                "state": "open",
                "state_reason": None,
                "labels": [{"name": "bug"}],
                "html_url": "https://github.com/org/repo/issues/14",
                "updated_at": "2026-12-05T14:00:00Z",
            }
        ],
        headers={"ETag": 'W/"boot1"'},
    )


def test_lifespan_startup_sync_indexes_initial_issues(tmp_path: Path) -> None:
    app = _make_sync_app(tmp_path, response=_sample_issue_response(), enable_background_sync=True)

    with TestClient(app) as client:
        health_resp = client.get("/health")

    assert health_resp.status_code == 200, f"GET /health failed: {health_resp.text}"
    assert health_resp.json() == {"status": "ok", "db_ready": True, "indexed_issues": 1}, (
        f"Expected startup sync to index 1 issue on boot, got {health_resp.text}"
    )


def test_lifespan_starts_background_sync_scheduler_when_enabled(tmp_path: Path) -> None:
    app = _make_sync_app(tmp_path, response=httpx.Response(200, json=[]), enable_background_sync=True)

    with TestClient(app):
        assert app.state.issue_sync_scheduler.is_running is True, "Lifespan startup must start background scheduler"


def test_lifespan_stops_background_sync_scheduler_on_shutdown(tmp_path: Path) -> None:
    app = _make_sync_app(tmp_path, response=httpx.Response(200, json=[]), enable_background_sync=True)

    with TestClient(app):
        pass

    assert app.state.issue_sync_scheduler.is_running is False, "Lifespan shutdown must stop background scheduler"


def test_lifespan_boots_healthy_when_startup_sync_fails(tmp_path: Path) -> None:
    app = _make_sync_app(
        tmp_path,
        response=httpx.Response(503, text="github unavailable"),
        enable_background_sync=True,
    )

    with TestClient(app) as client:
        health_resp = client.get("/health")

    assert health_resp.status_code == 200, f"App must boot even if GitHub fails at startup: {health_resp.text}"
    assert health_resp.json() == {"status": "ok", "db_ready": True, "indexed_issues": 0}


def test_lifespan_starts_scheduler_even_when_startup_sync_fails(tmp_path: Path) -> None:
    app = _make_sync_app(
        tmp_path,
        response=httpx.Response(503, text="github unavailable"),
        enable_background_sync=True,
    )

    with TestClient(app):
        assert app.state.issue_sync_scheduler.is_running is True, (
            "Scheduler should still start after startup sync outage"
        )


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="missing-header"),
        pytest.param({"X-Sidecar-Token": "wrong"}, id="wrong-token"),
    ],
)
def test_v1_router_rejects_missing_or_invalid_token(tmp_path: Path, headers: dict[str, str]) -> None:
    app = _make_app(tmp_path, token="super-secret")

    with TestClient(app) as client:
        response = client.get("/api/v1/auth/check", headers=headers)

    assert response.status_code == 401, (
        f"Expected 401 for headers={headers!r}, got {response.status_code}: {response.text}"
    )


def test_v1_router_accepts_valid_token(tmp_path: Path) -> None:
    app = _make_app(tmp_path, token="super-secret")

    with TestClient(app) as client:
        response = client.get("/api/v1/auth/check", headers={"X-Sidecar-Token": "super-secret"})

    assert response.status_code == 200, f"Expected 200 for valid token, got {response.status_code}: {response.text}"
    assert response.json() == {"status": "authenticated"}, f"Unexpected auth response: {response.text}"


def test_v1_router_returns_503_when_server_token_unset(tmp_path: Path) -> None:
    app = _make_app(tmp_path, token="")

    with TestClient(app) as client:
        response = client.get("/api/v1/auth/check", headers={"X-Sidecar-Token": "anything"})

    assert response.status_code == 503, (
        f"Expected 503 when server token unset, got {response.status_code}: {response.text}"
    )


def test_create_app_wires_quota_cache_and_maintenance_settings(tmp_path: Path) -> None:
    settings = SidecarSettings(
        ai_sidecar_token="wired-token",
        sidecar_db_path=tmp_path / "wired.db",
        embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS,
        issue_enable_background_sync=False,
        issue_cooldown_seconds=120,
        issue_daily_limit=3,
        issue_daily_request_limit=12,
        issue_global_hourly_limit=25,
        issue_global_hourly_request_limit=45,
        issue_global_daily_request_limit=150,
        issue_include_coords=True,
        issue_max_duplicate_comments_per_issue=4,
        issue_repeat_cache_ttl_seconds=600,
        issue_repeat_cache_max_entries=128,
        issue_fast_duplicate_max_distance=0.07,
    )
    app = create_app(settings=settings, embedder=StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS))

    limiter = app.state.rate_limiter
    service = app.state.issue_report_service
    scheduler = app.state.issue_sync_scheduler

    assert limiter._cooldown_seconds == 120
    assert limiter._daily_limit == 3
    assert limiter._daily_request_limit == 12
    assert limiter._global_hourly_limit == 25
    assert limiter._global_hourly_request_limit == 45
    assert limiter._global_daily_request_limit == 150
    assert service._include_coords is True
    assert service._max_duplicate_comments_per_issue == 4
    assert service._fast_duplicate_max_distance == pytest.approx(0.07)
    assert service._repeat_cache is not None
    assert service._repeat_cache.maxsize == 128
    assert scheduler._on_maintenance == limiter.prune_expired
