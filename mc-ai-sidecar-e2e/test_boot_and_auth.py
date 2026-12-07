"""Container boot, healthcheck, auth, and ETag sync E2E tests."""

from __future__ import annotations

import pytest

from helpers.container import SidecarFactory
from helpers.fake_servers import FakeGitHubServer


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


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="missing-token"),
        pytest.param({"X-Sidecar-Token": "wrong-token"}, id="wrong-token"),
    ],
)
def test_v1_auth_rejects_missing_or_invalid_token(
    start_sidecar: SidecarFactory,
    headers: dict[str, str],
) -> None:
    sidecar = start_sidecar(ISSUE_ENABLE_BACKGROUND_SYNC="false")

    resp = sidecar.get("/api/v1/auth/check", headers=headers)

    assert resp.status_code == 401, f"Expected 401 for {headers!r}, got {resp.status_code}: {resp.text}"


def test_v1_auth_accepts_valid_token(start_sidecar: SidecarFactory) -> None:
    sidecar = start_sidecar(ISSUE_ENABLE_BACKGROUND_SYNC="false")

    resp = sidecar.get("/api/v1/auth/check", headers=sidecar.auth_headers())

    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}\n{sidecar.logs()}"
    assert resp.json() == {"status": "authenticated"}
