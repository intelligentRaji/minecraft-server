"""Container boot, healthcheck, auth, security posture, and ETag sync E2E tests."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass
from pathlib import Path

import pytest

from helpers.container import (
    DEFAULT_CACHE_VOLUME,
    SidecarContainer,
    SidecarFactory,
    build_issue_payload,
    start_sidecar_container,
)
from helpers.fake_servers import FakeGeminiServer, FakeGitHubServer


@dataclass(frozen=True)
class _StatelessEnv:
    sidecar: SidecarContainer
    github: FakeGitHubServer
    gemini: FakeGeminiServer


@pytest.fixture(scope="module")
def _shared_stateless_env(
    sidecar_image: str,
    github_app_keypair: tuple[Path, bytes],
) -> Generator[_StatelessEnv]:
    """Single stateless container shared by zero-mutation auth and container-user checks."""
    github = FakeGitHubServer(repo="test-org/test-repo", app_public_key_pem=github_app_keypair[1])
    gemini = FakeGeminiServer()
    sidecar: SidecarContainer | None = None
    try:
        github.start()
        gemini.start()
        sidecar = start_sidecar_container(
            image=sidecar_image,
            github_base_url=github.container_base_url,
            gemini_base_url=gemini.container_base_url,
            github_app_private_key_host_path=github_app_keypair[0],
            cache_volume=DEFAULT_CACHE_VOLUME,
            env_overrides={"ISSUE_ENABLE_BACKGROUND_SYNC": "false"},
        )
        yield _StatelessEnv(sidecar=sidecar, github=github, gemini=gemini)
    finally:
        if sidecar is not None:
            sidecar.close()
        gemini.close()
        github.close()


@pytest.fixture
def stateless_env(_shared_stateless_env: _StatelessEnv) -> _StatelessEnv:
    _shared_stateless_env.github.reset()
    _shared_stateless_env.gemini.reset()
    return _shared_stateless_env


def test_container_boots_healthy_and_indexes_startup_issues(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
) -> None:
    fake_github.seed_issue(
        14,
        title="Waystone teleport underground in Twilight Forest",
        body="Player suffocates under terrain when warping.",
    )
    sidecar = start_sidecar()

    resp = sidecar.get("/health")

    assert resp.status_code == 200, f"Unexpected /health status: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    assert resp.json() == {"status": "ok", "db_ready": True, "indexed_issues": 1}
    assert len(fake_github.token_requests) == 1, (
        f"Expected startup sync to mint 1 GitHub App installation token via RS256 JWT, got {fake_github.token_requests}"
    )


def test_container_boots_healthy_when_startup_github_sync_returns_503(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
) -> None:
    fake_github.set_route_error("GET", "list", 503, {"message": "GitHub service unavailable"})
    sidecar = start_sidecar()

    resp = sidecar.get("/health")

    assert resp.status_code == 200, f"Unexpected /health status: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    assert resp.json() == {"status": "ok", "db_ready": True, "indexed_issues": 0}
    assert len(fake_github.list_requests) >= 1, "Expected startup sync to attempt GitHub list call"


def test_incremental_sync_uses_persisted_etag_for_not_modified(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
) -> None:
    fake_github.seed_issue(14, title="Existing server bug", body="Reproducible issue.")
    sidecar = start_sidecar()

    resp = sidecar.post("/api/v1/issues/sync", json_body={}, headers=sidecar.auth_headers())

    assert resp.status_code == 200, f"Sync failed: {resp.status_code} {resp.text}\n{sidecar.logs()}"
    assert resp.json() == {"status": "not_modified", "fetched_count": 0, "embedded_count": 0}
    assert len(fake_github.list_requests) >= 2
    assert fake_github.list_requests[-1]["if_none_match"] is not None


def test_container_runs_as_non_root_appuser(stateless_env: _StatelessEnv) -> None:
    username = stateless_env.sidecar.exec_output("id", "-un")
    uid = stateless_env.sidecar.exec_output("id", "-u")

    assert username == "appuser", f"Expected non-root container user 'appuser', got {username!r}"
    assert uid != "0", f"Container must not run as UID 0, got {uid!r}"


@pytest.mark.parametrize(
    ("method", "path", "headers"),
    [
        pytest.param("GET", "/api/v1/auth/check", {}, id="auth-check-missing-token"),
        pytest.param("GET", "/api/v1/auth/check", {"X-Sidecar-Token": "wrong-token"}, id="auth-check-wrong-token"),
        pytest.param("POST", "/api/v1/issues", {}, id="issues-missing-token"),
        pytest.param("POST", "/api/v1/issues", {"X-Sidecar-Token": "wrong-token"}, id="issues-wrong-token"),
        pytest.param("POST", "/api/v1/issues/sync", {}, id="sync-missing-token"),
    ],
)
def test_v1_auth_rejects_missing_or_invalid_token(
    stateless_env: _StatelessEnv,
    method: str,
    path: str,
    headers: dict[str, str],
) -> None:
    if method == "GET":
        resp = stateless_env.sidecar.get(path, headers=headers)
    else:
        body = build_issue_payload() if path == "/api/v1/issues" else {}
        resp = stateless_env.sidecar.post(path, json_body=body, headers=headers)

    assert resp.status_code == 401, (
        f"Expected 401 for {method} {path} headers={headers!r}, got {resp.status_code}: {resp.text}\n"
        f"{stateless_env.sidecar.logs()}"
    )
    assert stateless_env.gemini.call_count == 0, "Unauthorized request must never call Gemini"
    assert stateless_env.github.list_requests == [], "Unauthorized request must never call GitHub list API"
    assert stateless_env.github.created_issues == [], "Unauthorized request must never create GitHub issues"


def test_v1_auth_accepts_valid_token(stateless_env: _StatelessEnv) -> None:
    resp = stateless_env.sidecar.get("/api/v1/auth/check", headers=stateless_env.sidecar.auth_headers())

    assert resp.status_code == 200, (
        f"Expected 200, got {resp.status_code}: {resp.text}\n{stateless_env.sidecar.logs()}"
    )
    assert resp.json() == {"status": "authenticated"}


def test_v1_auth_fails_closed_with_503_when_token_unset(
    start_sidecar: SidecarFactory,
    fake_github: FakeGitHubServer,
    fake_gemini: FakeGeminiServer,
) -> None:
    sidecar = start_sidecar(AI_SIDECAR_TOKEN="", ISSUE_ENABLE_BACKGROUND_SYNC="false")

    health_resp = sidecar.get("/health")
    issue_resp = sidecar.post(
        "/api/v1/issues",
        json_body=build_issue_payload(),
        headers={"X-Sidecar-Token": "anything"},
    )

    assert health_resp.status_code == 200, (
        f"Expected /health 200 when token unset, got {health_resp.status_code}: {health_resp.text}\n{sidecar.logs()}"
    )
    assert issue_resp.status_code == 503, (
        f"Expected fail-closed 503 when AI_SIDECAR_TOKEN='', got {issue_resp.status_code}: {issue_resp.text}\n"
        f"{sidecar.logs()}"
    )
    assert fake_gemini.call_count == 0, "Unconfigured token must block before calling Gemini"
    assert fake_github.created_issues == [], "Unconfigured token must block before calling GitHub"
