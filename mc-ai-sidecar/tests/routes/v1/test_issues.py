"""Integration tests for POST /api/v1/issues and POST /api/v1/issues/sync."""

from __future__ import annotations

from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.issues.agent import IssueTriageError
from mc_ai_sidecar.issues.github_client import GitHubIssuesClient
from mc_ai_sidecar.issues.schemas import IssueTriageDecision
from mc_ai_sidecar.issues.sync import GITHUB_ISSUES_SYNC_KEY
from mc_ai_sidecar.main import create_app
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, StubEmbedder, StubGitHubTokenProvider, StubTriager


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
    triager: StubTriager,
) -> FastAPI:
    settings = SidecarSettings(
        ai_sidecar_token="secret-token",
        github_repo="org/repo",
        sidecar_db_path=tmp_path / "sidecar.db",
        embedding_dimensions=DEFAULT_CONCEPT_DIMENSIONS,
        issue_enable_background_sync=False,
    )
    github = GitHubIssuesClient(
        token_provider=StubGitHubTokenProvider("ghs_test"),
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
        triager=StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/issues", json=_request_payload())

    assert response.status_code == 401, f"Expected 401 without token, got {response.status_code}: {response.text}"


def test_post_issues_returns_422_for_invalid_payload(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
        triager=StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(raw_message="too short"),
        )

    assert response.status_code == 422, f"Expected 422 for short message, got {response.status_code}: {response.text}"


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
        triager=StubTriager(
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
    assert response.json() == {
        "outcome": "created",
        "issue_number": 47,
        "title": "Waystone suffocation bug",
        "issue_state": "open",
        "status_summary": "Open",
        "url": "https://github.com/org/repo/issues/47",
        "message": "Issue #47 created: Waystone suffocation bug",
        "retry_after_seconds": None,
    }


def test_post_issues_maps_triage_error_to_503_without_leaking_details(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
        triager=StubTriager(error=IssueTriageError("gemini down secret-trace")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(),
        )

    assert response.status_code == 503, f"Expected 503 on triage error, got {response.status_code}: {response.text}"
    assert response.json() == {"detail": "Issue triage service is temporarily unavailable."}


def test_post_issues_maps_github_error_to_502_without_leaking_details(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(500, text="github error secret-trace")),
        triager=StubTriager(IssueTriageDecision(decision="CREATE_NEW", formatted_title="Bug")),
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/v1/issues",
            headers={"X-Sidecar-Token": "secret-token"},
            json=_request_payload(),
        )

    assert response.status_code == 502, f"Expected 502 on GitHub failure, got {response.status_code}: {response.text}"
    assert response.json() == {"detail": "GitHub issue service is temporarily unavailable."}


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
        triager=StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/issues/sync", headers={"X-Sidecar-Token": "secret-token"})

    assert response.status_code == 200, f"Expected 200 on sync, got {response.status_code}: {response.text}"
    assert response.json() == {"status": "synced", "fetched_count": 1, "embedded_count": 1}


def test_post_issues_sync_full_query_ignores_saved_etag_and_since(tmp_path: Path) -> None:
    captured_headers: list[str | None] = []
    captured_since: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.append(request.headers.get("if-none-match"))
        captured_since.append(request.url.params.get("since"))
        return httpx.Response(200, json=[], headers={"ETag": 'W/"fresh"'})

    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(handler),
        triager=StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        app.state.db.set_sync_state(GITHUB_ISSUES_SYNC_KEY, etag='W/"old"', last_synced_at="2026-12-05T13:00:00Z")
        response = client.post("/api/v1/issues/sync?full=true", headers={"X-Sidecar-Token": "secret-token"})

    assert response.status_code == 200, f"Expected 200 on full sync, got {response.status_code}: {response.text}"
    assert captured_headers == [None], f"full=true must omit If-None-Match, got {captured_headers}"
    assert captured_since == [None], f"full=true must omit since param, got {captured_since}"


def test_post_issues_sync_maps_github_error_to_502_without_leaking_details(tmp_path: Path) -> None:
    app = _make_app(
        tmp_path,
        handler=httpx.MockTransport(lambda req: httpx.Response(503, text="upstream secret")),
        triager=StubTriager(IssueTriageDecision(decision="NOT_AN_ISSUE")),
    )

    with TestClient(app) as client:
        response = client.post("/api/v1/issues/sync", headers={"X-Sidecar-Token": "secret-token"})

    assert response.status_code == 502, f"Expected 502 on sync error, got {response.status_code}: {response.text}"
    assert response.json() == {"detail": "Failed to synchronize issues from GitHub."}
