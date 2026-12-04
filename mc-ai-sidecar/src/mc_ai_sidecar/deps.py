"""Typed FastAPI dependency providers backed by app.state."""

from __future__ import annotations

from fastapi import Request

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues.index import HybridIssueIndex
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
