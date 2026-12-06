"""Orchestration service for handling in-game /issue reports end to end."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

from mc_ai_sidecar.issues.agent import IssueTriager
from mc_ai_sidecar.issues.formatting import (
    LiveGitHubIssue,
    build_live_status_summary,
    normalize_labels,
    render_duplicate_comment,
    render_new_issue_body,
    sanitize_minecraft_text,
    sanitize_title,
)
from mc_ai_sidecar.issues.github_client import GitHubClientError, GitHubIssuesClient
from mc_ai_sidecar.issues.index import HybridIssueIndex, IndexedIssue, summarize_body
from mc_ai_sidecar.issues.schemas import (
    IssueReportRequest,
    IssueReportResponse,
    IssueState,
    IssueTriageDecision,
)
from mc_ai_sidecar.rate_limit import SidecarRateLimiter

logger = logging.getLogger(__name__)

DEFAULT_NOT_AN_ISSUE_GUIDANCE = (
    "That looks like a gameplay question rather than a bug report. "
    "Please use /issue only for server bugs or improvement ideas."
)
HTTP_MISSING_ISSUE_STATUSES = frozenset({404, 410})


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _as_issue_state(raw_state: str) -> IssueState:
    return "closed" if raw_state == "closed" else "open"


def _live_to_indexed(live: LiveGitHubIssue) -> IndexedIssue:
    return IndexedIssue(
        issue_number=live.issue_number,
        title=live.title,
        body_summary=summarize_body(live.body),
        state=live.state,
        state_reason=live.state_reason,
        labels=live.labels,
        html_url=live.html_url,
        updated_at=live.updated_at,
    )


class IssueReportService:
    """Coordinates rate limiting, hybrid duplicate search, ADK triage, and GitHub API mutations."""

    def __init__(
        self,
        *,
        index: HybridIssueIndex,
        github_client: GitHubIssuesClient,
        triager: IssueTriager,
        rate_limiter: SidecarRateLimiter,
        search_top_k: int,
        closed_window_days: int,
        include_coords: bool,
        comment_on_duplicate: bool,
    ) -> None:
        self._index = index
        self._github = github_client
        self._triager = triager
        self._rate_limiter = rate_limiter
        self._search_top_k = search_top_k
        self._closed_window_days = closed_window_days
        self._include_coords = include_coords
        self._comment_on_duplicate = comment_on_duplicate

    async def handle_report(self, request: IssueReportRequest) -> IssueReportResponse:
        """Process a player's /issue report and return pure structured outcome data."""
        cooldown = self._rate_limiter.check_cooldown(request.player_uuid)
        if not cooldown.allowed:
            return IssueReportResponse(
                outcome="rate_limited",
                message=cooldown.reason or "Please wait before submitting another report.",
                retry_after_seconds=cooldown.retry_after_seconds,
            )

        self._rate_limiter.record_request(request.player_uuid)

        candidates = await self._index.search(
            request.raw_message,
            top_k=self._search_top_k,
            closed_window_days=self._closed_window_days,
        )
        decision = await self._triager.triage(request, candidates)

        if decision.decision == "NOT_AN_ISSUE":
            return self._handle_not_an_issue(decision)

        if decision.decision == "DUPLICATE_FOUND" and decision.duplicate_issue_number is not None:
            duplicate_response = await self._handle_duplicate(request, decision)
            if duplicate_response is not None:
                return duplicate_response

        return await self._handle_create_new(request, decision)

    @staticmethod
    def _handle_not_an_issue(decision: IssueTriageDecision) -> IssueReportResponse:
        guidance = (decision.player_guidance or "").strip() or DEFAULT_NOT_AN_ISSUE_GUIDANCE
        return IssueReportResponse(outcome="not_an_issue", message=guidance)

    async def _handle_duplicate(
        self,
        request: IssueReportRequest,
        decision: IssueTriageDecision,
    ) -> IssueReportResponse | None:
        issue_number = decision.duplicate_issue_number
        if issue_number is None:
            return None

        try:
            live_issue = await self._github.get_issue_with_comments(issue_number)
        except GitHubClientError as err:
            if err.status_code in HTTP_MISSING_ISSUE_STATUSES:
                logger.warning(
                    "Matched duplicate #%d returned HTTP %s on GitHub; "
                    "pruning from local index and falling back to CREATE_NEW.",
                    issue_number,
                    err.status_code,
                )
                self._best_effort_index_delete(issue_number)
                return None
            raise

        await self._best_effort_index_upsert(_live_to_indexed(live_issue))

        if self._comment_on_duplicate and live_issue.state == "open":
            comment_body = render_duplicate_comment(
                request,
                include_coords=self._include_coords,
                reported_at=_utc_now(),
            )
            try:
                await self._github.create_comment(live_issue.issue_number, body=comment_body)
            except GitHubClientError as err:
                logger.warning("Failed to post duplicate comment on #%d: %s", live_issue.issue_number, err)

        status_summary = build_live_status_summary(live_issue)
        explanation = (decision.duplicate_explanation or "").strip()
        message = explanation or f"This issue is already reported (#{live_issue.issue_number})."

        return IssueReportResponse(
            outcome="duplicate",
            issue_number=live_issue.issue_number,
            title=sanitize_minecraft_text(live_issue.title) or f"Issue #{live_issue.issue_number}",
            issue_state=_as_issue_state(live_issue.state),
            status_summary=status_summary,
            url=live_issue.html_url,
            message=message,
        )

    async def _handle_create_new(
        self,
        request: IssueReportRequest,
        decision: IssueTriageDecision,
    ) -> IssueReportResponse:
        quota = self._rate_limiter.check_create_quota(request.player_uuid)
        if not quota.allowed:
            return IssueReportResponse(
                outcome="rate_limited",
                message=quota.reason or "Issue creation quota exceeded.",
                retry_after_seconds=quota.retry_after_seconds,
            )

        labels = normalize_labels(decision.labels, category_hint=request.category_hint)
        title = sanitize_title(decision.formatted_title or "", fallback=request.raw_message)
        body = render_new_issue_body(
            request,
            decision,
            labels=labels,
            include_coords=self._include_coords,
            reported_at=_utc_now(),
        )

        created = await self._github.create_issue(title=title, body=body, labels=labels)
        self._rate_limiter.record_created(request.player_uuid)
        await self._best_effort_index_upsert(created)

        return IssueReportResponse(
            outcome="created",
            issue_number=created.issue_number,
            title=created.title,
            issue_state=_as_issue_state(created.state),
            status_summary="Open",
            url=created.html_url,
            message=f"Issue #{created.issue_number} created: {created.title}",
        )

    async def _best_effort_index_upsert(self, issue: IndexedIssue) -> None:
        try:
            await self._index.upsert_issues([issue])
        except Exception:
            logger.exception("Write-through index upsert failed for GitHub issue #%d.", issue.issue_number)

    def _best_effort_index_delete(self, issue_number: int) -> None:
        try:
            self._index.delete_issue(issue_number)
        except Exception:
            logger.exception("Failed to prune deleted GitHub issue #%d from local index.", issue_number)
