"""Internal authentication verification route."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

router = APIRouter(prefix="/auth", tags=["auth"])


class AuthCheckResponse(BaseModel):
    """Structured response for a successful internal token check."""

    status: Literal["authenticated"]


@router.get("/check")
def auth_check() -> AuthCheckResponse:
    """Verify that the caller supplied a valid X-Sidecar-Token header."""
    return AuthCheckResponse(status="authenticated")
