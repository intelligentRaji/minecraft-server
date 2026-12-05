"""Internal authentication guards for mod-to-sidecar requests."""

from __future__ import annotations

import hmac
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.deps import get_settings


def require_sidecar_token(
    settings: Annotated[SidecarSettings, Depends(get_settings)],
    x_sidecar_token: Annotated[str | None, Header(alias="X-Sidecar-Token")] = None,
) -> None:
    """Validate the X-Sidecar-Token header against the configured AI_SIDECAR_TOKEN."""
    expected = settings.ai_sidecar_token
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Sidecar authentication token is not configured.",
        )
    if not x_sidecar_token or not hmac.compare_digest(x_sidecar_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Sidecar-Token header.",
        )
