"""Integration tests for POST /api/v1/issues, POST /api/v1/issues/sync, and startup sync lifespan."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.issues.agent import IssueTriageError
from mc_ai_sidecar.issues.github_client import GitHubIssuesClient
from mc_ai_sidecar.issues.index import IssueSearchHits
from mc_ai_sidecar.issues.schemas import IssueReportRequest, IssueTriageDecision
from mc_ai_sidecar.main import create_app
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, StubEmbedder


class _StaticTriager:
    def __init__(self, decision: IssueTriageDecision | None = None, *, error: Exception | None = None) -> None:
        self._decision = decision
        self._error = error

    async def triage(self, request: IssueReportRequest, candidates: IssueSearchHits) -> IssueTriageDecision:
        if self._error is not None:
            raise self._error
        assert self._decision is not None
        return self._decision


def _request_payload(*, raw_message: str = "waystone teleports me into solid stone blocks") -> dict[str, object]:
    return {
        "player_uuid": "069a79f4-44e9-4726-a5be-fca90e38aaf5",
        "player_name": "Wakaria",
        "category_hint": "bug",
        "raw_message": raw_message,
        "context": {
            "dimension": "twilightforest:twilight_forest",
            "biome": "twilightforest:firefly_forest",
            "held_item": "waystones:warp_stone",
            "health": 14.0,
            "game_mode": "survival",
            "coordinates": None,
            "server_version": "Forge 1.20.1",
        },
    }


def _make_app(
    tmp_path: Path,
    *,
    handler: httpx.MockTransport,
    triager: _StaticTriager,
    enable_background_sync: bool = False,
) -> FastAPI:
    settings = SidecarSettings(
        ai_sidecar_token="secret-token",
        github_token="ghp_test",
        github_repo="org/repo",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS,
        issue_enable_background_sync=enable_background_sync,
    )
    github = GitHubIssuesClient(
        token=settings.github_token,
        repo=settings.github_repo,
        api_base_url=settings.github_api_base_url,
        transport=handler,
    )
    return create_app(
        settings,
        embedder=StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS),
        github_client=github,
        triager=triager,
    )


def test_post_issues_requires_sidecar_token(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
        triager=_StaticTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/issues", json=_request_payload())

    assert response.status_code == 401, f"Expected 401 without token, got {response.status_code}: {response.text}"


@pytest.mark.parametrize("bad_message", ["too short", "           "])
def test_post_issues_rejects_short_or_blank_raw_message(tmp_path: Path, bad_message: str) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
        triager=_StaticTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(raw_message=bad_message),
        )

    assert response.status_code == 422, f"Expected 422 for {bad_message!r}, got {response.status_code}: {response.text}"


def test_post_issues_returns_created_response(tmp_path: Path) -> None:
    def gh_handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/repos/org/repo/issues":
            return httpx.Response(
                201,
                json={
                    "number": 47,
                    "title": "Waystone suffocation bug",
                    "body": "## Summary\nSuffocation.",
                    "state": "open",
                    "state_reason": None,
                    "labels": [{"name": "bug"}, {"name": "player-report"}],
                    "html_url": "https://github.com/org/repo/issues/47",
                    "updated_at": "2026-12-05T14:00:00Z",
                },
            )
        return httpx.Response(404)

    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(gh_handler),
        triager=_StaticTriager(
            IssueTriageDecision(
                decision="CREATE_NEW",
                formatted_title="Waystone suffocation bug",
                summary="Suffocation.",
                labels=["bug", "player-report"],
            )
        ),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(),
        )

    assert response.status_code == 200, f"Expected 200 on create, got {response.status_code}: {response.text}"
    body = response.json()
    assert body["outcome"] == "created"
    assert body["issue_number"] == 47
    assert body["url"] == "https://github.com/org/repo/issues/47"


def test_post_issues_maps_triage_error_to_503(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
        triager=_StaticTriager(error=IssueTriageError("gemini down")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(),
        )

    assert response.status_code == 503, f"Expected 503 on triage error, got {response.status_code}: {response.text}"


def test_post_issues_maps_github_error_to_502(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(500, text="github error")),
        triager=_StaticTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Bug")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(),
        )

    assert response.status_code == 502, f"Expected 502 on GitHub failure, got {response.status_code}: {response.text}"


def test_post_issues_sync_returns_synced_counts(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(
            lambda req: httpx.Response(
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
                headers={"ETag": 'W/"sync1"'},
            )
        ),
        triager=_StaticTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/issues/sync", headers={"X-Sidecar-Token": "secret-token"})

    assert response.status_code == 200, f"Expected 200 on sync, got {response.status_code}: {response.text}"
    assert response.json() == {"status": "synced", "fetched_count": 1, "embedded_count": 1}


def test_lifespan_startup_sync_indexes_issues_and_survives_github_outage(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(503, text="github unavailable")),
        triager=_StaticTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
        enable_background_sync=True,
    )

    with TestClient(app) as client:
        health_resp = client.get("/health")
        assert app.state.issue_sync_scheduler.is_running is True, (
            "Scheduler should still start after startup sync error"
        )

    assert health_resp.status_code == 200, f"App must boot even if GitHub fails at startup: {health_resp.text}"
    assert app.state.issue_sync_scheduler.is_running is False, "Lifespan shutdown must stop scheduler"
