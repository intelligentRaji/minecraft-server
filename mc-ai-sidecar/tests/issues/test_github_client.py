"""Direct unit tests for GitHubIssuesClient using httpx.MockTransport."""

from __future__ import annotations

import json

import httpx
import pytest

from mc_ai_sidecar.issues.github_client import GitHubClientError
from tests.fakes import StubGitHubTokenProvider
from tests.issues.conftest import GitHubClientFactory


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
async def test_github_client_is_configured(
    make_github_client: GitHubClientFactory,
    token: str,
    repo: str,
    expected: bool,
) -> None:
    client = make_github_client(lambda req: httpx.Response(200, json=[]), token=token, repo=repo)

    assert client.is_configured is expected, f"is_configured mismatch for token={token!r}, repo={repo!r}"


async def test_unconfigured_client_raises_before_making_http_request(make_github_client: GitHubClientFactory) -> None:
    transport_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal transport_called
        transport_called = True
        return httpx.Response(200, json=[])

    client = make_github_client(handler, token="", repo="org/repo")

    with pytest.raises(GitHubClientError, match="not configured"):
        await client.fetch_issues()

    assert transport_called is False, "Unconfigured client must fail fast without hitting HTTP transport"


async def test_request_invalidates_token_and_retries_once_on_401(make_github_client: GitHubClientFactory) -> None:
    seen_auth_headers: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_auth_headers.append(request.headers["Authorization"])
        if len(seen_auth_headers) == 1:
            return httpx.Response(401, json={"message": "Bad credentials"})
        return httpx.Response(200, json=[_issue_json(10)])

    provider = StubGitHubTokenProvider("ghs_expired", "ghs_fresh")
    client = make_github_client(handler, token_provider=provider)

    page = await client.fetch_issues()

    assert [i.issue_number for i in page.issues] == [10]
    assert seen_auth_headers == ["Bearer ghs_expired", "Bearer ghs_fresh"]
    assert provider.invalidated_tokens == ["ghs_expired"]


async def test_fetch_issues_filters_pull_requests_and_follows_pagination(
    make_github_client: GitHubClientFactory,
) -> None:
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

    client = make_github_client(handler, token="test-token")

    page = await client.fetch_issues()

    assert page.not_modified is False
    assert page.etag == 'W/"page1-etag"', f"Expected first-page ETag preserved, got {page.etag!r}"
    assert [i.issue_number for i in page.issues] == [10, 12], (
        f"Expected PR #11 filtered and page 2 fetched, got {[i.issue_number for i in page.issues]}"
    )
    assert len(seen_urls) == 2, f"Expected 2 paginated requests, got {seen_urls}"


async def test_fetch_issues_returns_not_modified_on_304(make_github_client: GitHubClientFactory) -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured_headers.update(dict(request.headers))
        return httpx.Response(304)

    client = make_github_client(handler, token="test-token")

    page = await client.fetch_issues(since="2026-12-05T00:00:00Z", etag='W/"abc"')

    assert page.not_modified is True, f"Expected not_modified=True on 304, got {page}"
    assert page.issues == []
    assert page.etag == 'W/"abc"'
    assert captured_headers.get("if-none-match") == 'W/"abc"'


@pytest.mark.parametrize(
    ("response", "error_fragment"),
    [
        pytest.param(httpx.Response(200, text="not-json"), "Invalid JSON", id="invalid-json"),
        pytest.param(httpx.Response(200, json={"unexpected": "dict"}), "Expected JSON list", id="non-list-json"),
        pytest.param(httpx.Response(200, json=[{"missing": "fields"}]), "Unexpected GitHub issue item", id="bad-item"),
    ],
)
async def test_fetch_issues_raises_github_client_error_on_malformed_payload(
    make_github_client: GitHubClientFactory,
    response: httpx.Response,
    error_fragment: str,
) -> None:
    client = make_github_client(lambda req: response, token="test-token")

    with pytest.raises(GitHubClientError, match=error_fragment):
        await client.fetch_issues()


async def test_get_issue_with_comments_returns_live_issue_and_tail_comments(
    make_github_client: GitHubClientFactory,
) -> None:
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

    client = make_github_client(handler, token="test-token")

    live = await client.get_issue_with_comments(14, recent_comments=2)

    assert live.issue_number == 14
    assert [c.body for c in live.recent_comments] == ["second", "third"], (
        f"Expected last 2 comments, got {live.recent_comments}"
    )


async def test_get_issue_with_comments_default_retains_maintainer_update_behind_bot_comments(
    make_github_client: GitHubClientFactory,
) -> None:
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

    client = make_github_client(handler, token="test-token")

    live = await client.get_issue_with_comments(14)

    assert live.recent_comments[0].body == "Fix coming soon.", (
        f"Expected default recent_comments window to keep admin comment behind bot comments, got {live.recent_comments}"
    )
    assert len(live.recent_comments) == 4


@pytest.mark.parametrize(
    ("comments_response", "expected_authors_and_bodies"),
    [
        pytest.param(
            httpx.Response(200, json=[{"user": None, "body": None, "created_at": "2026-12-01T00:00:00Z"}]),
            [("unknown", "")],
            id="ghost-user-and-null-body",
        ),
        pytest.param(httpx.Response(500, text="comments error"), [], id="non-200-comments-ignored"),
        pytest.param(httpx.Response(200, json={"not": "a-list"}), [], id="non-list-comments-ignored"),
    ],
)
async def test_get_issue_with_comments_handles_ghost_user_and_comment_degradation(
    make_github_client: GitHubClientFactory,
    comments_response: httpx.Response,
    expected_authors_and_bodies: list[tuple[str, str]],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/14"):
            return httpx.Response(200, json=_issue_json(14))
        return comments_response

    client = make_github_client(handler, token="test-token")

    live = await client.get_issue_with_comments(14)

    assert [(c.author, c.body) for c in live.recent_comments] == expected_authors_and_bodies


async def test_create_issue_sends_payload_and_returns_indexed_issue(make_github_client: GitHubClientFactory) -> None:
    captured_body: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/repos/org/repo/issues"
        captured_body.update(json.loads(request.content.decode("utf-8")))
        return httpx.Response(201, json=_issue_json(47))

    client = make_github_client(handler, token="test-token")

    created = await client.create_issue(
        title="Bug title",
        body="## Summary\nDetails",
        labels=["bug", "player-report"],
    )

    assert created.issue_number == 47
    assert captured_body == {"title": "Bug title", "body": "## Summary\nDetails", "labels": ["bug", "player-report"]}


async def test_create_comment_raises_github_client_error_on_http_failure(
    make_github_client: GitHubClientFactory,
) -> None:
    client = make_github_client(lambda req: httpx.Response(403, text="rate limit exceeded"), token="test-token")

    with pytest.raises(GitHubClientError) as exc_info:
        await client.create_comment(14, body="test")

    assert exc_info.value.status_code == 403, f"Expected status_code=403, got {exc_info.value.status_code}"


async def test_network_error_is_wrapped_in_github_client_error(make_github_client: GitHubClientFactory) -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = make_github_client(failing_handler, token="test-token")

    with pytest.raises(GitHubClientError, match="GitHub HTTP request failed"):
        await client.fetch_issues()
