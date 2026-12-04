"""Authenticated v1 API router (all child routes require X-Sidecar-Token by default)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from mc_ai_sidecar.auth import require_sidecar_token

from . import auth

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_sidecar_token)])
router.include_router(auth.router)

__all__ = ["router"]
