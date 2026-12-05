"""Shared pytest fixtures for mc-ai-sidecar issue module tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Coroutine
from typing import Protocol

import httpx
import pytest

from mc_ai_sidecar.issues.github_client import GitHubIssuesClient

type MockHandler = (
    Callable[[httpx.Request], httpx.Response] | Callable[[httpx.Request], Coroutine[None, None, httpx.Response]]
)


class GitHubClientFactory(Protocol):
    """Factory that constructs and tracks GitHubIssuesClient instances for automatic teardown."""

    def __call__(
        self,
        handler: MockHandler,
        *,
        token: str = "tok",
        repo: str = "org/repo",
        api_base_url: str = "https://api.github.com",
    ) -> GitHubIssuesClient: ...


@pytest.fixture
async def make_github_client() -> AsyncGenerator[GitHubClientFactory]:
    """Create mock-transport GitHubIssuesClient instances and close each independently on teardown."""
    clients: list[GitHubIssuesClient] = []

    def _factory(
        handler: MockHandler,
        *,
        token: str = "tok",
        repo: str = "org/repo",
        api_base_url: str = "https://api.github.com",
    ) -> GitHubIssuesClient:
        client = GitHubIssuesClient(
            token=token,
            repo=repo,
            api_base_url=api_base_url,
            transport=httpx.MockTransport(handler),
        )
        clients.append(client)
        return client

    try:
        yield _factory
    finally:
        errors: list[Exception] = []
        for client in clients:
            try:
                await client.aclose()
            except Exception as err:
                errors.append(err)
        if errors:
            raise errors[0]
