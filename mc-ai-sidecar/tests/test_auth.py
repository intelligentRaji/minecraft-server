"""Direct unit tests for internal sidecar authentication guard and auth check handler."""

from __future__ import annotations

import pytest
from fastapi import HTTPException, status

from mc_ai_sidecar.auth import require_sidecar_token
from mc_ai_sidecar.config import SidecarSettings
from mc_ai_sidecar.routes.v1.auth import AuthCheckResponse, auth_check


def test_require_sidecar_token_raises_503_when_server_token_unset() -> None:
    settings = SidecarSettings(ai_sidecar_token="")

    with pytest.raises(HTTPException) as exc_info:
        require_sidecar_token(settings, x_sidecar_token="any-token")

    assert exc_info.value.status_code == status.HTTP_503_SERVICE_UNAVAILABLE, (
        f"Expected 503 when server token unset, got {exc_info.value.status_code} ({exc_info.value.detail!r})"
    )
    assert "not configured" in str(exc_info.value.detail).lower()


@pytest.mark.parametrize("provided_token", [None, "", "wrong-token", "super-secret "])
def test_require_sidecar_token_raises_401_for_missing_or_mismatched_token(provided_token: str | None) -> None:
    settings = SidecarSettings(ai_sidecar_token="super-secret")

    with pytest.raises(HTTPException) as exc_info:
        require_sidecar_token(settings, x_sidecar_token=provided_token)

    assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED, (
        f"Expected 401 for token={provided_token!r}, got {exc_info.value.status_code} ({exc_info.value.detail!r})"
    )
    assert "x-sidecar-token" in str(exc_info.value.detail).lower()


def test_require_sidecar_token_accepts_exact_matching_token() -> None:
    settings = SidecarSettings(ai_sidecar_token="super-secret")

    require_sidecar_token(settings, x_sidecar_token="super-secret")


def test_auth_check_handler_returns_authenticated_response() -> None:
    response = auth_check()

    assert response == AuthCheckResponse(status="authenticated"), f"Unexpected auth_check response: {response}"
