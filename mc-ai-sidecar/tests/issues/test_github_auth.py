"""Direct unit tests for GitHubAppTokenProvider RS256 JWT minting, caching, and validation."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from mc_ai_sidecar.issues.github_auth import GitHubAppTokenProvider, GitHubClientError
from tests.fakes import FakeClock


@pytest.fixture(scope="module")
def rsa_keypair_pem() -> tuple[bytes, bytes]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return private_pem, public_pem


@pytest.fixture
def key_file(tmp_path: Path, rsa_keypair_pem: tuple[bytes, bytes]) -> Path:
    path = tmp_path / "github-app.pem"
    path.write_bytes(rsa_keypair_pem[0])
    return path


@pytest.mark.parametrize(
    ("app_id", "installation_id", "create_key", "expected"),
    [
        pytest.param("", "987654", True, False, id="missing-app-id"),
        pytest.param("bad app id", "987654", True, False, id="whitespace-app-id"),
        pytest.param("123456", "", True, False, id="missing-installation-id"),
        pytest.param("123456", "../other", True, False, id="traversal-installation-id"),
        pytest.param("123456", "987654", False, False, id="missing-key-file"),
        pytest.param("123456", "987654", True, True, id="valid-app-config"),
    ],
)
async def test_is_configured_validates_all_github_app_credentials(
    tmp_path: Path,
    rsa_keypair_pem: tuple[bytes, bytes],
    app_id: str,
    installation_id: str,
    create_key: bool,
    expected: bool,
) -> None:
    pem_path = tmp_path / "app.pem"
    if create_key:
        pem_path.write_bytes(rsa_keypair_pem[0])

    provider = GitHubAppTokenProvider(
        app_id=app_id,
        installation_id=installation_id,
        private_key_path=pem_path,
        repo="test-org/test-repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(500)),
    )
    try:
        assert provider.is_configured is expected
    finally:
        await provider.aclose()


async def test_get_token_signs_rs256_jwt_scopes_repo_and_caches_until_refresh_buffer(
    key_file: Path,
    rsa_keypair_pem: tuple[bytes, bytes],
) -> None:
    clock = FakeClock(start=1_700_000_000.0)
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        exp_iso = datetime.fromtimestamp(clock.now + 3600.0, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return httpx.Response(
            201,
            json={"token": f"ghs_minted_{len(calls)}", "expires_at": exp_iso},
        )

    provider = GitHubAppTokenProvider(
        app_id="123456",
        installation_id="987654",
        private_key_path=key_file,
        repo="test-org/test-repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
        clock=clock,
        refresh_buffer_seconds=120.0,
    )
    try:
        first_token = await provider.get_token()
        clock.advance(3400.0)
        cached_token = await provider.get_token()
        clock.advance(100.0)
        refreshed_token = await provider.get_token()
    finally:
        await provider.aclose()

    assert first_token == "ghs_minted_1"
    assert cached_token == "ghs_minted_1", "Token outside refresh buffer must be reused from cache"
    assert refreshed_token == "ghs_minted_2", "Token inside refresh buffer must be re-minted"
    assert len(calls) == 2

    req = calls[0]
    assert req.method == "POST"
    assert req.url.path == "/app/installations/987654/access_tokens"
    assert json.loads(req.content.decode("utf-8")) == {
        "repositories": ["test-repo"],
        "permissions": {"issues": "write"},
    }
    raw_jwt = req.headers["Authorization"].removeprefix("Bearer ")
    claims = jwt.decode(
        raw_jwt,
        rsa_keypair_pem[1],
        algorithms=["RS256"],
        options={"verify_exp": False},
    )
    assert claims["iss"] == "123456"
    assert claims["iat"] == 1_700_000_000 - 60
    assert claims["exp"] == 1_700_000_000 + 540


async def test_invalidate_only_clears_matching_token(key_file: Path) -> None:
    clock = FakeClock(start=1_700_000_000.0)
    counter = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal counter
        counter += 1
        exp_iso = datetime.fromtimestamp(clock.now + 3600.0, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        return httpx.Response(201, json={"token": f"ghs_tok_{counter}", "expires_at": exp_iso})

    provider = GitHubAppTokenProvider(
        app_id="123456",
        installation_id="987654",
        private_key_path=key_file,
        repo="test-org/test-repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
        clock=clock,
    )
    try:
        tok1 = await provider.get_token()
        provider.invalidate("ghs_stale_other")
        still_tok1 = await provider.get_token()
        provider.invalidate(tok1)
        tok2 = await provider.get_token()
    finally:
        await provider.aclose()

    assert tok1 == "ghs_tok_1"
    assert still_tok1 == "ghs_tok_1", "Invalidating a different token must keep cached token"
    assert tok2 == "ghs_tok_2", "Invalidating the active token must trigger a fresh mint"


async def test_get_token_raises_on_non_rsa_or_corrupt_private_key(tmp_path: Path) -> None:
    ec_key = ec.generate_private_key(ec.SECP256R1())
    ec_path = tmp_path / "ec.pem"
    ec_path.write_bytes(
        ec_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )

    provider = GitHubAppTokenProvider(
        app_id="123456",
        installation_id="987654",
        private_key_path=ec_path,
        repo="test-org/test-repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: httpx.Response(201, json={"token": "ghs_x"})),
    )
    try:
        with pytest.raises(GitHubClientError, match="RSA private key"):
            await provider.get_token()
    finally:
        await provider.aclose()


@pytest.mark.parametrize(
    ("response", "expected_status"),
    [
        pytest.param(httpx.Response(401, json={"message": "Bad JWT"}), 401, id="http-401"),
        pytest.param(httpx.Response(503, text="upstream outage"), 503, id="http-503"),
        pytest.param(httpx.Response(201, json={"token": "   "}), None, id="empty-token"),
        pytest.param(httpx.Response(201, text="not-json"), None, id="malformed-json"),
    ],
)
async def test_get_token_fails_closed_on_upstream_token_errors(
    key_file: Path,
    response: httpx.Response,
    expected_status: int | None,
) -> None:
    provider = GitHubAppTokenProvider(
        app_id="123456",
        installation_id="987654",
        private_key_path=key_file,
        repo="test-org/test-repo",
        api_base_url="https://api.github.com",
        transport=httpx.MockTransport(lambda req: response),
    )
    try:
        with pytest.raises(GitHubClientError) as exc_info:
            await provider.get_token()
    finally:
        await provider.aclose()

    assert exc_info.value.status_code == expected_status
