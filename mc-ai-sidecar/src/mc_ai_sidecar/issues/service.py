"""Orchestration service for handling in-game /issue reports end to end."""

from __future__ import annotations

import hashlib
import logging
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime

from cachetools import TTLCache

from mc_ai_sidecar.db import SidecarDatabase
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
from mc_ai_sidecar.issues.index import HybridIssueIndex, IndexedIssue, IssueSearchHit, IssueSearchHits, summarize_body
from mc_ai_sidecar.issues.schemas import (
    IssueReportRequest,
    IssueReportResponse,
    IssueState,
    IssueTriageDecision,
)
from mc_ai_sidecar.rate_limit import RateLimitResult, SidecarRateLimiter

logger = logging.getLogger(__name__)

DEFAULT_NOT_AN_ISSUE_GUIDANCE = (
    "That looks like a gameplay question rather than a bug report. "
    "Please use /issue only for server bugs or improvement ideas."
)
HTTP_MISSING_ISSUE_STATUSES = frozenset({404, 410})
WHITESPACE_RUN_PATTERN = re.compile(r"\s+")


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


def _repeat_cache_key(request: IssueReportRequest) -> str:
    normalized = WHITESPACE_RUN_PATTERN.sub(" ", request.raw_message.strip().lower())
    category = request.category_hint or ""
    digest = hashlib.sha256(f"{category}\n{normalized}".encode()).hexdigest()
    return f"{request.player_uuid}:{digest}"


class IssueReportService:
    """Coordinates rate limiting, repeat caching, hybrid duplicate search, ADK triage, and GitHub API mutations."""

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
        db: SidecarDatabase | None = None,
        max_duplicate_comments_per_issue: int = 5,
        repeat_cache_ttl_seconds: int = 1800,
        repeat_cache_max_entries: int = 500,
        fast_duplicate_max_distance: float = 0.0,
        timer: Callable[[], float] = time.time,
    ) -> None:
        self._index = index
        self._db = db if db is not None else index.db
        self._github = github_client
        self._triager = triager
        self._rate_limiter = rate_limiter
        self._search_top_k = search_top_k
        self._closed_window_days = closed_window_days
        self._include_coords = include_coords
        self._comment_on_duplicate = comment_on_duplicate
        self._max_duplicate_comments_per_issue = max_duplicate_comments_per_issue
        self._fast_duplicate_max_distance = fast_duplicate_max_distance
        self._timer = timer
        self._in_flight: set[str] = set()
        self._repeat_cache: TTLCache[str, IssueReportResponse] | None = (
            TTLCache(maxsize=repeat_cache_max_entries, ttl=repeat_cache_ttl_seconds, timer=timer)
            if repeat_cache_ttl_seconds > 0
            else None
        )

    async def handle_report(self, request: IssueReportRequest) -> IssueReportResponse:
        """Process a player's /issue report and return pure structured outcome data."""
        if request.player_uuid in self._in_flight:
            return IssueReportResponse(
                outcome="rate_limited",
                message="Your previous report is still being processed. Please wait.",
            )

        self._in_flight.add(request.player_uuid)
        try:
            return await self._process_report(request)
        finally:
            self._in_flight.discard(request.player_uuid)

    @staticmethod
    def _rate_limited_response(result: RateLimitResult, fallback_message: str) -> IssueReportResponse:
        return IssueReportResponse(
            outcome="rate_limited",
            message=result.reason or fallback_message,
            retry_after_seconds=result.retry_after_seconds,
        )

    async def _process_report(self, request: IssueReportRequest) -> IssueReportResponse:
        cooldown = self._rate_limiter.check_cooldown(request.player_uuid)
        if not cooldown.allowed:
            return self._rate_limited_response(cooldown, "Please wait before submitting another report.")

        ai_quota = self._rate_limiter.check_ai_quota(request.player_uuid)
        if not ai_quota.allowed:
            return self._rate_limited_response(ai_quota, "AI issue triage limit reached. Please try again later.")

        self._rate_limiter.record_request(request.player_uuid)

        cache_key = _repeat_cache_key(request)
        if self._repeat_cache is not None:
            cached = self._repeat_cache.get(cache_key)
            if cached is not None:
                return cached

        candidates = await self._index.search(
            request.raw_message,
            top_k=self._search_top_k,
            closed_window_days=self._closed_window_days,
        )

        fast_hit = self._select_fast_duplicate(candidates)
        if fast_hit is not None:
            fast_decision = IssueTriageDecision(
                decision="DUPLICATE_FOUND",
                duplicate_issue_number=fast_hit.issue.issue_number,
            )
            fast_response = await self._handle_duplicate(request, fast_decision)
            if fast_response is not None:
                self._cache_response(cache_key, fast_response)
                return fast_response
            candidates = [hit for hit in candidates if hit.issue.issue_number != fast_hit.issue.issue_number]

        self._rate_limiter.record_ai_request(request.player_uuid)
        decision = await self._triager.triage(request, candidates)

        top_distance = candidates[0].vector_distance if candidates else None
        logger.info(
            "Issue triage completed: decision=%s top_vector_distance=%s candidate_count=%d",
            decision.decision,
            f"{top_distance:.4f}" if top_distance is not None else "none",
            len(candidates),
        )

        if decision.decision == "NOT_AN_ISSUE":
            response = self._handle_not_an_issue(decision)
            self._cache_response(cache_key, response)
            return response

        if decision.decision == "DUPLICATE_FOUND" and decision.duplicate_issue_number is not None:
            duplicate_response = await self._handle_duplicate(request, decision)
            if duplicate_response is not None:
                self._cache_response(cache_key, duplicate_response)
                return duplicate_response

        created_response = await self._handle_create_new(request, decision)
        if created_response.outcome != "rate_limited":
            self._cache_response(cache_key, created_response)
        return created_response

    def _select_fast_duplicate(self, candidates: IssueSearchHits) -> IssueSearchHit | None:
        if self._fast_duplicate_max_distance <= 0.0 or not candidates:
            return None
        top_hit = candidates[0]
        if top_hit.issue.state != "open" or top_hit.vector_distance is None:
            return None
        if top_hit.vector_distance <= self._fast_duplicate_max_distance:
            return top_hit
        return None

    def _cache_response(self, cache_key: str, response: IssueReportResponse) -> None:
        if self._repeat_cache is not None:
            self._repeat_cache[cache_key] = response

    @staticmethod
    def _handle_not_an_issue(decision: IssueTriageDecision) -> IssueReportResponse:
        guidance = sanitize_minecraft_text(decision.player_guidance or "") or DEFAULT_NOT_AN_ISSUE_GUIDANCE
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

        if self._should_post_duplicate_comment(request.player_uuid, live_issue):
            comment_body = render_duplicate_comment(
                request,
                include_coords=self._include_coords,
                reported_at=_utc_now(),
            )
            try:
                await self._github.create_comment(live_issue.issue_number, body=comment_body)
                self._best_effort_record_duplicate_comment(request.player_uuid, live_issue.issue_number)
            except GitHubClientError as err:
                logger.warning("Failed to post duplicate comment on #%d: %s", live_issue.issue_number, err)

        status_summary = build_live_status_summary(live_issue)
        explanation = sanitize_minecraft_text(decision.duplicate_explanation or "")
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

    def _should_post_duplicate_comment(self, player_uuid: str, live_issue: LiveGitHubIssue) -> bool:
        if not self._comment_on_duplicate or live_issue.state != "open":
            return False
        if self._max_duplicate_comments_per_issue <= 0:
            return False
        if self._db.has_player_commented_on_issue(player_uuid, live_issue.issue_number):
            return False
        current_count = self._db.count_duplicate_comments_for_issue(live_issue.issue_number)
        return current_count < self._max_duplicate_comments_per_issue

    def _best_effort_record_duplicate_comment(self, player_uuid: str, issue_number: int) -> None:
        try:
            self._db.record_duplicate_comment(player_uuid, issue_number, commented_at=self._timer())
        except Exception:
            logger.exception("Failed to record duplicate comment state for issue #%d.", issue_number)

    async def _handle_create_new(
        self,
        request: IssueReportRequest,
        decision: IssueTriageDecision,
    ) -> IssueReportResponse:
        quota = self._rate_limiter.check_create_quota(request.player_uuid)
        if not quota.allowed:
            return self._rate_limited_response(quota, "Issue creation quota exceeded.")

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
