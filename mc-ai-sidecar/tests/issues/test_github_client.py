"""Direct unit tests for GitHubIssuesClient using httpx.MockTransport."""

from __future__ import annotations

import json

import httpx
import pytest

from mc_ai_sidecar.issues.github_client import GitHubClientError, GitHubIssuesClient


def _issue_json(number: int, *, is_pr: bool = False, state: str = "open") -> dict[str, object]:
    item: dict[str, object] = {
        "number": number,
        "title": f"Issue #{number}",
        "body": f"Details for issue {number}.",
        "state": state,
        "state_reason": "completed" if state == "closed" else None,
        "labels": [{"name": "bug"}],
        "html_url": f"https://github.com/org/repo/issues/{number}",
        "updated_at": "2026-12-05T00:00:00Z",
    }
    if is_pr:
        item["pull_request"] = {"url": f"https://api.github.com/repos/org/repo/pulls/{number}"}
    return item


@pytest.mark.parametrize(
    ("token", "repo", "expected"),
    [
        pytest.param("", "org/repo", False, id="missing-token"),
        pytest.param("ghp_tok", "", False, id="missing-repo"),
        pytest.param("ghp_tok", "invalid-slug", False, id="repo-missing-slash"),
        pytest.param("ghp_tok", "org/repo", True, id="valid-config"),
    ],
)
async def test_github_client_is_configured(token: str, repo: str, expected: bool) -> None:
    client = GitHubIssuesClient(
        token=token,
        repo=repo,
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[])),
    )
    try:
        assert client.is_configured is expected, f"is_configured mismatch for token={token!r}, repo={repo!r}"
    finally:
        await client.aclose()


async def test_fetch_issues_filters_pull_requests_and_follows_pagination() -> None:
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        assert request.headers["Authorization"] == "Bearer test-token"
        if "page=2" not in str(request.url):
            return httpx.Response(
                200,
                json=[_issue_json(10), _issue_json(11, is_pr=True)],
                headers={
                    "ETag": 'W/"page1-etag"',
                    "Link": '<https://api.github.com/repos/org/repo/issues?page=2>; rel="next"',
                },
            )
        return httpx.Response(200, json=[_issue_json(12)])

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    try:
        page = await client.fetch_issues()
    finally:
        await client.aclose()

    assert page.not_modified is False
    assert page.etag == 'W/"page1-etag"', f"Expected first-page ETag preserved, got {page.etag!r}"
    assert [i.issue_number for i in page.issues] == [10, 12], (
        f"Expected PR #11 filtered and page 2 fetched, got {[i.issue_number for i in page.issues]}"
    )
    assert len(seen_urls) == 2, f"Expected 2 paginated requests, got {seen_urls}"


async def test_fetch_issues_returns_not_modified_on_304() -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(304)

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    try:
        page = await client.fetch_issues(since="2026-12-05T00:00:00Z", etag='W/"abc"')
    finally:
        await client.aclose()

    assert page.not_modified is True, f"Expected not_modified=True on 304, got {page}"
    assert page.issues == []
    assert page.etag == 'W/"abc"'
    assert captured_headers.get("if-none-match") == 'W/"abc"'


async def test_get_issue_with_comments_returns_live_issue_and_tail_comments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/14"):
            return httpx.Response(200, json=_issue_json(14))
        if request.url.path.endswith("/issues/14/comments"):
            return httpx.Response(
                200,
                json=[
                    {"user": {"login": "p1"}, "body": "first", "created_at": "2026-12-01T00:00:00Z"},
                    {"user": {"login": "p2"}, "body": "second", "created_at": "2026-12-02T00:00:00Z"},
                    {"user": {"login": "admin"}, "body": "third", "created_at": "2026-12-03T00:00:00Z"},
                ],
            )
        return httpx.Response(404)

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    try:
        live = await client.get_issue_with_comments(14, recent_comments=2)
    finally:
        await client.aclose()

    assert live.issue_number == 14
    assert [c.body for c in live.recent_comments] == ["second", "third"], (
        f"Expected last 2 comments, got {live.recent_comments}"
    )


async def test_get_issue_with_comments_default_retains_maintainer_update_behind_bot_comments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/14"):
            return httpx.Response(200, json=_issue_json(14))
        if request.url.path.endswith("/issues/14/comments"):
            return httpx.Response(
                200,
                json=[
                    {"user": {"login": "admin"}, "body": "Fix coming soon.", "created_at": "2026-12-01T00:00:00Z"},
                    {
                        "user": {"login": "bot"},
                        "body": "### Additional Occurrence (`P1`)",
                        "created_at": "2026-12-02T00:00:00Z",
                    },
                    {
                        "user": {"login": "bot"},
                        "body": "### Additional Occurrence (`P2`)",
                        "created_at": "2026-12-03T00:00:00Z",
                    },
                    {
                        "user": {"login": "bot"},
                        "body": "### Additional Occurrence (`P3`)",
                        "created_at": "2026-12-04T00:00:00Z",
                    },
                ],
            )
        return httpx.Response(404)

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    try:
        live = await client.get_issue_with_comments(14)
    finally:
        await client.aclose()

    assert live.recent_comments[0].body == "Fix coming soon.", (
        f"Expected default recent_comments window to keep admin comment behind bot comments, got {live.recent_comments}"
    )
    assert len(live.recent_comments) == 4


async def test_create_issue_sends_payload_and_returns_indexed_issue() -> None:
    captured_body: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/repos/org/repo/issues"
        captured_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(201, json=_issue_json(47))

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )
    try:
        created = await client.create_issue(
            title="Bug title",
            body="## Summary\nDetails",
            labels=["bug", "player-report"],
        )
    finally:
        await client.aclose()

    assert created.issue_number == 47
    assert captured_body == {"title": "Bug title", "body": "## Summary\nDetails", "labels": ["bug", "player-report"]}


async def test_create_comment_raises_github_client_error_on_http_failure() -> None:
    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(403, text="rate limit exceeded")),
    )
    try:
        with pytest.raises(GitHubClientError) as exc_info:
            await client.create_comment(14, body="test")
    finally:
        await client.aclose()

    assert exc_info.value.status_code == 403, f"Expected status_code=403, got {exc_info.value.status_code}"


async def test_network_error_is_wrapped_in_github_client_error() -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = GitHubIssuesClient(
        token="test-token",
        repo="org/repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(failing_handler),
    )
    try:
        with pytest.raises(GitHubClientError, match="GitHub HTTP request failed"):
            await client.fetch_issues()
    finally:
        await client.aclose()
