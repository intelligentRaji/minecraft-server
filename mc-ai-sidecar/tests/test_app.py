"""Integration wiring tests for FastAPI lifespan, /health, and protected /api/v1 routes."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.embeddings import FastEmbedProvider
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.main import create_app
from mc_ai_sidecar.rate_limit import SidecarRateLimiter
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, StubEmbedder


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


def test_create_app_wires_default_fastembed_provider_and_state(tmp_path: Path) -> None:
    settings = SidecarSettings(sidecar_db_path=tmp_path / "sidecar.db")

    app = create_app(settings)

    assert isinstance(app.state.embedder, FastEmbedProvider), (
        f"Expected default FastEmbedProvider, got {type(app.state.embedder)}"
    )
    assert isinstance(app.state.rate_limiter, SidecarRateLimiter)
    assert isinstance(app.state.issue_index, HybridIssueIndex)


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
