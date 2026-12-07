"""Pytest fixtures for hermetic mc-ai-sidecar Docker container E2E tests."""

from __future__ import annotations

import os
from collections.abc import Generator
from pathlib import Path

import pytest

from helpers.container import (
    DEFAULT_CACHE_VOLUME,
    SidecarContainer,
    SidecarFactory,
    ensure_e2e_image,
    start_sidecar_container,
)
from helpers.fake_servers import (
    FakeGeminiServer,
    FakeGitHubServer,
    generate_ephemeral_github_app_keypair,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SIDECAR_ROOT = REPO_ROOT / "mc-ai-sidecar"
DEFAULT_E2E_IMAGE = "ghcr.io/intelligentraji/mc-ai-sidecar:e2e"


@pytest.fixture(scope="session")
def sidecar_image() -> str:
    """Build (or reuse SIDECAR_E2E_IMAGE) the real mc-ai-sidecar Docker image once per session."""
    override = os.environ.get("SIDECAR_E2E_IMAGE", "").strip()
    if override:
        return override
    ensure_e2e_image(DEFAULT_E2E_IMAGE, str(SIDECAR_ROOT))
    return DEFAULT_E2E_IMAGE


@pytest.fixture(scope="session")
def github_app_keypair(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, bytes]:
    """Generate an ephemeral RSA-2048 GitHub App keypair readable by container appuser."""
    private_pem, public_pem = generate_ephemeral_github_app_keypair()
    key_dir = tmp_path_factory.mktemp("github_app")
    key_path = key_dir / "github-app.pem"
    key_path.write_bytes(private_pem)
    key_path.chmod(0o644)
    return key_path, public_pem


@pytest.fixture
def fake_github(github_app_keypair: tuple[Path, bytes]) -> Generator[FakeGitHubServer]:
    server = FakeGitHubServer(repo="test-org/test-repo", app_public_key_pem=github_app_keypair[1])
    try:
        server.start()
        yield server
    finally:
        server.close()


@pytest.fixture
def fake_gemini() -> Generator[FakeGeminiServer]:
    server = FakeGeminiServer()
    try:
        server.start()
        yield server
    finally:
        server.close()


@pytest.fixture
def start_sidecar(
    sidecar_image: str,
    github_app_keypair: tuple[Path, bytes],
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> Generator[SidecarFactory]:
    """Factory starting isolated mc-ai-sidecar containers with guaranteed teardown on failure."""
    started: list[SidecarContainer] = []

    def _factory(**env_overrides: str) -> SidecarContainer:
        container = start_sidecar_container(
            image=sidecar_image,
            github_base_url=fake_github.container_base_url,
            gemini_base_url=fake_gemini.container_base_url,
            github_app_private_key_host_path=github_app_keypair[0],
            cache_volume=DEFAULT_CACHE_VOLUME,
            env_overrides=env_overrides,
        )
        started.append(container)
        return container

    try:
        yield _factory
    finally:
        for container in reversed(started):
            container.close()
