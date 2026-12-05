"""Authenticated v1 endpoints for reporting issues and triggering GitHub index sync."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from mc_ai_sidecar.deps import get_issue_report_service, get_issue_sync_service
from mc_ai_sidecar.issues.agent import IssueTriageError
from mc_ai_sidecar.issues.github_client import GitHubClientError
from mc_ai_sidecar.issues.schemas import IssueReportRequest, IssueReportResponse, IssueSyncResponse
from mc_ai_sidecar.issues.service import IssueReportService
from mc_ai_sidecar.issues.sync import IssueSyncService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/issues", tags=["issues"])


@router.post("")
async def report_issue(
    payload: IssueReportRequest,
    service: Annotated[IssueReportService, Depends(get_issue_report_service)],
) -> IssueReportResponse:
    """Triage a player's in-game /issue report and return structured duplicate/creation outcome."""
    try:
        return await service.handle_report(payload)
    except IssueTriageError as err:
        logger.warning("Issue triage failed: %s", err)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Issue triage service is temporarily unavailable.",
        ) from None
    except GitHubClientError as err:
        logger.warning("GitHub API call failed during issue reporting: %s", err)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GitHub issue service is temporarily unavailable.",
        ) from None


@router.post("/sync")
async def sync_issues(
    sync_service: Annotated[IssueSyncService, Depends(get_issue_sync_service)],
    full: Annotated[bool, Query(description="Force a full resync ignoring saved ETag and cursor.")] = False,
) -> IssueSyncResponse:
    """Trigger an on-demand GitHub issues sync into the local hybrid index."""
    try:
        return await sync_service.sync_once(full=full)
    except GitHubClientError as err:
        logger.warning("Manual GitHub issue sync failed: %s", err)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to synchronize issues from GitHub.",
        ) from None
