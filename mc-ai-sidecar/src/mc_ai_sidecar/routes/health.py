"""Public healthcheck route."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.deps import get_db

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Structured readiness payload returned by GET /health."""

    status: Literal["ok"]
    db_ready: bool
    indexed_issues: int


@router.get("/health")
def health(db: Annotated[SidecarDatabase, Depends(get_db)]) -> HealthResponse:
    """Return container readiness and local index status."""
    indexed_issues = db.count_indexed_issues() if db.is_initialized else 0
    return HealthResponse(
        status="ok",
        db_ready=db.is_initialized,
        indexed_issues=indexed_issues,
    )
