"""GitHub App RS256 JWT + short-lived installation token authentication."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
from pydantic import BaseModel, ValidationError

GITHUB_API_VERSION = "2026-03-10"
DEFAULT_AUTH_TIMEOUT_SECONDS = 15.0
JWT_CLOCK_SKEW_SECONDS = 60
JWT_EXPIRY_SECONDS = 540
DEFAULT_TOKEN_REFRESH_BUFFER_SECONDS = 120.0
DEFAULT_INSTALLATION_TOKEN_TTL_SECONDS = 3600.0
APP_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
INSTALLATION_ID_PATTERN = re.compile(r"^[0-9]+$")


class GitHubClientError(RuntimeError):
    """Raised when a GitHub REST API or GitHub App auth call fails."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GitHubTokenProvider(Protocol):
    """Protocol providing short-lived GitHub App installation tokens."""

    @property
    def is_configured(self) -> bool: ...

    async def get_token(self) -> str: ...

    def invalidate(self, failed_token: str | None = None) -> None: ...

    async def aclose(self) -> None: ...


class _InstallationTokenPayload(BaseModel):
    token: str
    expires_at: str | None = None


def _parse_iso_timestamp(raw: str | None) -> float | None:
    if not raw:
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.timestamp()


class GitHubAppTokenProvider:
    """Mints and caches least-privilege GitHub App installation tokens via RS256 JWT."""

    def __init__(
        self,
        *,
        app_id: str,
        installation_id: str,
        private_key_path: Path,
        repo: str,
        api_base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.time,
        refresh_buffer_seconds: float = DEFAULT_TOKEN_REFRESH_BUFFER_SECONDS,
    ) -> None:
        self._app_id = app_id.strip()
        self._installation_id = installation_id.strip()
        self._private_key_path = private_key_path
        self._repo = repo.strip().strip("/")
        self._api_base_url = api_base_url.rstrip("/")
        self._clock = clock
        self._refresh_buffer_seconds = max(0.0, float(refresh_buffer_seconds))
        self._lock = asyncio.Lock()
        self._private_key: RSAPrivateKey | None = None
        self._cached_token: str | None = None
        self._expires_at: float = 0.0
        self._client = httpx.AsyncClient(
            base_url=self._api_base_url,
            timeout=DEFAULT_AUTH_TIMEOUT_SECONDS,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": GITHUB_API_VERSION,
                "User-Agent": "mc-ai-sidecar/0.1.0",
            },
            transport=transport,
        )

    @property
    def is_configured(self) -> bool:
        return bool(
            APP_ID_PATTERN.fullmatch(self._app_id)
            and INSTALLATION_ID_PATTERN.fullmatch(self._installation_id)
            and self._private_key_path.is_file()
        )

    async def aclose(self) -> None:
        """Close the underlying httpx AsyncClient."""
        await self._client.aclose()

    def invalidate(self, failed_token: str | None = None) -> None:
        """Drop cached installation token if it matches failed_token (or unconditionally if None)."""
        if failed_token is None or self._cached_token == failed_token:
            self._cached_token = None
            self._expires_at = 0.0

    async def get_token(self) -> str:
        """Return a valid cached installation token or mint a fresh one."""
        async with self._lock:
            now = self._clock()
            if self._cached_token is not None and now < self._expires_at - self._refresh_buffer_seconds:
                return self._cached_token
            return await self._refresh_token_locked()

    def _load_private_key(self) -> RSAPrivateKey:
        if self._private_key is not None:
            return self._private_key
        try:
            pem_bytes = self._private_key_path.read_bytes()
            loaded = serialization.load_pem_private_key(pem_bytes, password=None)
        except (OSError, ValueError, TypeError) as err:
            raise GitHubClientError("Failed to load GitHub App private key.") from err
        if not isinstance(loaded, RSAPrivateKey):
            raise GitHubClientError("GitHub App private key must be an RSA private key.")
        self._private_key = loaded
        return loaded

    def _create_app_jwt(self) -> str:
        now = int(self._clock())
        payload: dict[str, Any] = {
            "iat": now - JWT_CLOCK_SKEW_SECONDS,
            "exp": now + JWT_EXPIRY_SECONDS,
            "iss": self._app_id,
        }
        return jwt.encode(payload, self._load_private_key(), algorithm="RS256")

    async def _refresh_token_locked(self) -> str:
        if not APP_ID_PATTERN.fullmatch(self._app_id) or not INSTALLATION_ID_PATTERN.fullmatch(self._installation_id):
            raise GitHubClientError("GitHub App credentials are not configured.")

        app_jwt = self._create_app_jwt()
        request_body: dict[str, Any] = {"permissions": {"issues": "write"}}
        if "/" in self._repo:
            repo_name = self._repo.split("/", 1)[1].strip()
            if repo_name:
                request_body["repositories"] = [repo_name]

        try:
            response = await self._client.post(
                f"/app/installations/{self._installation_id}/access_tokens",
                headers={"Authorization": f"Bearer {app_jwt}"},
                json=request_body,
            )
        except httpx.HTTPError as err:
            raise GitHubClientError(f"GitHub App token request failed: {err}") from err

        if not response.is_success:
            raise GitHubClientError(
                f"Failed to mint GitHub App installation token (HTTP {response.status_code}).",
                status_code=response.status_code,
            )

        try:
            parsed = _InstallationTokenPayload.model_validate_json(response.content)
        except ValidationError as err:
            raise GitHubClientError("Unexpected GitHub App installation token payload.") from err

        token = parsed.token.strip()
        if not token:
            raise GitHubClientError("GitHub App installation token payload was empty.")

        expires_at = _parse_iso_timestamp(parsed.expires_at)
        if expires_at is None:
            expires_at = self._clock() + DEFAULT_INSTALLATION_TOKEN_TTL_SECONDS

        self._cached_token = token
        self._expires_at = expires_at
        return token
