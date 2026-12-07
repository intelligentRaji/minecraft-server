"""Async GitHub REST API client for syncing, verifying, creating, and commenting on issues."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, Field, ValidationError

from mc_ai_sidecar.issues.formatting import GitHubComment, LiveGitHubIssue
from mc_ai_sidecar.issues.github_auth import GITHUB_API_VERSION, GitHubClientError, GitHubTokenProvider
from mc_ai_sidecar.issues.index import IndexedIssue, summarize_body

DEFAULT_TIMEOUT_SECONDS = 15.0
PER_PAGE_LIMIT = 100
DEFAULT_RECENT_COMMENTS = 20
MAX_SYNC_PAGES = 10
MAX_ERROR_BODY_CHARS = 300
NEXT_LINK_PATTERN = re.compile(r'<([^>]+)>;\s*rel="next"')


@dataclass(frozen=True)
class IssueListPage:
    """Result of syncing repository issues from GitHub (supporting 304 Not Modified)."""

    not_modified: bool
    issues: list[IndexedIssue]
    etag: str | None


class _GitHubLabelPayload(BaseModel):
    name: str


class _GitHubUserPayload(BaseModel):
    login: str


class _GitHubIssuePayload(BaseModel):
    number: int
    title: str
    body: str | None = None
    state: str
    state_reason: str | None = None
    labels: list[_GitHubLabelPayload] = Field(default_factory=list)
    html_url: str
    updated_at: str
    pull_request: object | None = None


class _GitHubCommentPayload(BaseModel):
    user: _GitHubUserPayload | None = None
    body: str | None = None
    created_at: str


def _parse_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    match = NEXT_LINK_PATTERN.search(link_header)
    return match.group(1) if match else None


def _to_indexed_issue(payload: _GitHubIssuePayload) -> IndexedIssue:
    return IndexedIssue(
        issue_number=payload.number,
        title=payload.title,
        body_summary=summarize_body(payload.body),
        state=payload.state,
        state_reason=payload.state_reason,
        labels=tuple(label.name for label in payload.labels),
        html_url=payload.html_url,
        updated_at=payload.updated_at,
    )


class GitHubIssuesClient:
    """Thin async httpx client scoped to GitHub repository Issues REST endpoints."""

    def __init__(
        self,
        *,
        token_provider: GitHubTokenProvider,
        repo: str,
        api_base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token_provider = token_provider
        self._repo = repo.strip().strip("/")
        self._api_base_url = api_base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self._api_base_url,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": GITHUB_API_VERSION,
                "User-Agent": "mc-ai-sidecar/0.1.0",
            },
            transport=transport,
        )

    @property
    def is_configured(self) -> bool:
        return bool(self._token_provider.is_configured and "/" in self._repo)

    async def aclose(self) -> None:
        """Close the underlying httpx AsyncClient and token provider."""
        try:
            await self._client.aclose()
        finally:
            await self._token_provider.aclose()

    async def fetch_issues(self, *, since: str | None = None, etag: str | None = None) -> IssueListPage:
        """Fetch repository issues (excluding PRs), honoring ETag 304 and Link pagination."""
        params: dict[str, str | int] = {
            "state": "all",
            "per_page": PER_PAGE_LIMIT,
            "sort": "updated",
            "direction": "desc",
        }
        if since:
            params["since"] = since

        issues: list[IndexedIssue] = []
        next_url: str | None = f"/repos/{self._repo}/issues"
        first_page_etag: str | None = None

        for page_num in range(MAX_SYNC_PAGES):
            if next_url is None:
                break
            extra_headers = {"If-None-Match": etag} if page_num == 0 and etag else None
            response = await self._request(
                "GET",
                next_url,
                extra_headers=extra_headers,
                params=params if page_num == 0 else None,
            )
            if page_num == 0 and response.status_code == httpx.codes.NOT_MODIFIED:
                return IssueListPage(not_modified=True, issues=[], etag=etag)
            self._raise_for_error(response, context="fetch GitHub issues")

            if page_num == 0:
                first_page_etag = response.headers.get("ETag")

            page_items = self._parse_issue_list(response)
            for item in page_items:
                if item.pull_request is not None:
                    continue
                issues.append(_to_indexed_issue(item))

            next_url = _parse_next_link(response.headers.get("Link"))

        return IssueListPage(not_modified=False, issues=issues, etag=first_page_etag)

    async def get_issue_with_comments(
        self,
        issue_number: int,
        *,
        recent_comments: int = DEFAULT_RECENT_COMMENTS,
    ) -> LiveGitHubIssue:
        """Fetch live issue state/labels plus the most recent comments for duplicate verification."""
        issue_resp = await self._request("GET", f"/repos/{self._repo}/issues/{issue_number}")
        self._raise_for_error(issue_resp, context=f"fetch GitHub issue #{issue_number}")
        payload = self._parse_single_issue(issue_resp)

        comments: tuple[GitHubComment, ...] = ()
        if recent_comments > 0:
            comments_resp = await self._request(
                "GET",
                f"/repos/{self._repo}/issues/{issue_number}/comments",
                params={"per_page": PER_PAGE_LIMIT},
            )
            if comments_resp.status_code == httpx.codes.OK:
                parsed_comments = self._parse_comment_list(comments_resp)
                comments = tuple(
                    GitHubComment(
                        author=c.user.login if c.user else "unknown",
                        body=c.body or "",
                        created_at=c.created_at,
                    )
                    for c in parsed_comments[-recent_comments:]
                )

        return LiveGitHubIssue(
            issue_number=payload.number,
            title=payload.title,
            body=payload.body or "",
            state=payload.state,
            state_reason=payload.state_reason,
            labels=tuple(label.name for label in payload.labels),
            html_url=payload.html_url,
            updated_at=payload.updated_at,
            recent_comments=comments,
        )

    async def create_issue(self, *, title: str, body: str, labels: Sequence[str]) -> IndexedIssue:
        """Create a new GitHub issue and return its IndexedIssue representation."""
        response = await self._request(
            "POST",
            f"/repos/{self._repo}/issues",
            json={"title": title, "body": body, "labels": list(labels)},
        )
        self._raise_for_error(response, context="create GitHub issue")
        return _to_indexed_issue(self._parse_single_issue(response))

    async def create_comment(self, issue_number: int, *, body: str) -> None:
        """Append a comment to an existing GitHub issue."""
        response = await self._request(
            "POST",
            f"/repos/{self._repo}/issues/{issue_number}/comments",
            json={"body": body},
        )
        self._raise_for_error(response, context=f"comment on GitHub issue #{issue_number}")

    async def _request(
        self,
        method: str,
        url: str,
        *,
        extra_headers: dict[str, str] | None = None,
        params: dict[str, str | int] | None = None,
        json: dict[str, str | list[str]] | None = None,
    ) -> httpx.Response:
        if not self.is_configured:
            raise GitHubClientError("GitHub App credentials or repository slug are not configured.")

        for attempt in range(2):
            token = await self._token_provider.get_token()
            headers = {"Authorization": f"Bearer {token}"}
            if extra_headers:
                headers.update(extra_headers)
            try:
                response = await self._client.request(method, url, headers=headers, params=params, json=json)
            except httpx.HTTPError as err:
                raise GitHubClientError(f"GitHub HTTP request failed: {err}") from err
            if response.status_code == httpx.codes.UNAUTHORIZED and attempt == 0:
                self._token_provider.invalidate(token)
                continue
            return response

        raise GitHubClientError("GitHub request retry loop terminated unexpectedly.")

    @staticmethod
    def _raise_for_error(response: httpx.Response, *, context: str) -> None:
        if response.is_success:
            return
        raise GitHubClientError(
            f"Failed to {context} (HTTP {response.status_code}): {response.text[:MAX_ERROR_BODY_CHARS]}",
            status_code=response.status_code,
        )

    @staticmethod
    def _parse_single_issue(response: httpx.Response) -> _GitHubIssuePayload:
        try:
            return _GitHubIssuePayload.model_validate_json(response.content)
        except ValidationError as err:
            raise GitHubClientError(f"Unexpected GitHub issue payload: {err}") from err

    @staticmethod
    def _parse_issue_list(response: httpx.Response) -> list[_GitHubIssuePayload]:
        try:
            raw_items: object = response.json()
        except ValueError as err:
            raise GitHubClientError(f"Invalid JSON from GitHub issues list: {err}") from err
        if not isinstance(raw_items, list):
            raise GitHubClientError("Expected JSON list from GitHub issues endpoint.")
        try:
            return [_GitHubIssuePayload.model_validate(item) for item in raw_items]
        except ValidationError as err:
            raise GitHubClientError(f"Unexpected GitHub issue item payload: {err}") from err

    @staticmethod
    def _parse_comment_list(response: httpx.Response) -> list[_GitHubCommentPayload]:
        try:
            raw_items: object = response.json()
        except ValueError as err:
            raise GitHubClientError(f"Invalid JSON from GitHub comments list: {err}") from err
        if not isinstance(raw_items, list):
            return []
        try:
            return [_GitHubCommentPayload.model_validate(item) for item in raw_items]
        except ValidationError:
            return []
