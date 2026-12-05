"""Typed FastAPI dependency providers backed by app.state."""

from __future__ import annotations

from fastapi import Request

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues.index import HybridIssueIndex
from mc_ai_sidecar.issues.service import IssueReportService
from mc_ai_sidecar.issues.sync import IssueSyncService
from mc_ai_sidecar.rate_limit import SidecarRateLimiter


def get_settings(request: Request) -> SidecarSettings:
    """Return the active SidecarSettings attached to the FastAPI app."""
    settings: SidecarSettings = request.app.state.settings
    return settings


def get_db(request: Request) -> SidecarDatabase:
    """Return the initialized SidecarDatabase attached to the FastAPI app."""
    db: SidecarDatabase = request.app.state.db
    return db


def get_rate_limiter(request: Request) -> SidecarRateLimiter:
    """Return the shared SidecarRateLimiter attached to the FastAPI app."""
    limiter: SidecarRateLimiter = request.app.state.rate_limiter
    return limiter


def get_issue_index(request: Request) -> HybridIssueIndex:
    """Return the shared HybridIssueIndex attached to the FastAPI app."""
    index: HybridIssueIndex = request.app.state.issue_index
    return index


def get_issue_report_service(request: Request) -> IssueReportService:
    """Return the shared IssueReportService attached to the FastAPI app."""
    service: IssueReportService = request.app.state.issue_report_service
    return service


def get_issue_sync_service(request: Request) -> IssueSyncService:
    """Return the shared IssueSyncService attached to the FastAPI app."""
    sync_service: IssueSyncService = request.app.state.issue_sync_service
    return sync_service
