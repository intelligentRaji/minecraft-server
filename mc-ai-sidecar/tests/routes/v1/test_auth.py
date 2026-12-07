"""Direct unit tests for the GET /api/v1/auth/check handler."""

from __future__ import annotations

from mc_ai_sidecar.routes.v1.auth import AuthCheckResponse, auth_check


def test_auth_check_handler_returns_authenticated_response() -> None:
    response = auth_check()

    assert response == AuthCheckResponse(status="authenticated"), f"Unexpected auth_check response: {response}"
