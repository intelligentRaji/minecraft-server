"""Tests for FastAPI application lifespan, /health, and X-Sidecar-Token authentication."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.main import create_app

from .conftest import DeterministicConceptEmbedder


def test_health_endpoint_reports_initialized_db(
    tmp_path: Path,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    settings = SidecarSettings(
        ai_sidecar_token="secret-token",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=concept_embedder.dimensions,
    )
    app = create_app(settings, embedder=concept_embedder)

    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "db_ready": True, "indexed_issues": 0}


def test_auth_check_rejects_missing_and_invalid_tokens(
    tmp_path: Path,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    settings = SidecarSettings(
        ai_sidecar_token="super-secret",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=concept_embedder.dimensions,
    )
    app = create_app(settings, embedder=concept_embedder)

    with TestClient(app) as client:
        missing = client.get("/api/v1/auth/check")
        wrong = client.get("/api/v1/auth/check", headers={"X-Sidecar-Token": "wrong"})
        valid = client.get("/api/v1/auth/check", headers={"X-Sidecar-Token": "super-secret"})

    assert missing.status_code == 401
    assert wrong.status_code == 401
    assert valid.status_code == 200
    assert valid.json() == {"status": "authenticated"}


def test_auth_check_returns_503_when_server_token_unset(
    tmp_path: Path,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    settings = SidecarSettings(
        ai_sidecar_token="",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=concept_embedder.dimensions,
    )
    app = create_app(settings, embedder=concept_embedder)

    with TestClient(app) as client:
        response = client.get("/api/v1/auth/check", headers={"X-Sidecar-Token": "anything"})

    assert response.status_code == 503
