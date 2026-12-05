"""Shared pytest fixtures and automatic environment isolation for mc-ai-sidecar tests."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.db import SidecarDatabase
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, DeterministicConceptEmbedder

AMBIENT_ENV_KEYS: frozenset[str] = frozenset(
    {
        "GOOGLE_API_KEY",
        "GOOGLE_GENAI_USE_VERTEXAI",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_LOCATION",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
    }
)


@pytest.fixture(autouse=True)
def _isolate_sidecar_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Strip ambient SidecarSettings, GenAI, and proxy env vars so host/CI shell state cannot leak into tests."""
    setting_keys = {name.upper() for name in SidecarSettings.model_fields} | AMBIENT_ENV_KEYS
    for env_key in list(os.environ):
        if env_key.upper() in setting_keys:
            monkeypatch.delenv(env_key, raising=False)


@pytest.fixture
def concept_embedder() -> DeterministicConceptEmbedder:
    return DeterministicConceptEmbedder()


@pytest.fixture
def initialized_db(tmp_path: Path) -> Generator[SidecarDatabase]:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS)
    try:
        db.initialize()
        yield db
    finally:
        db.close()
