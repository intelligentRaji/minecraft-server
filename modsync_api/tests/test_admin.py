"""Tests for the in-container admin CLI (app/admin.py)."""

from __future__ import annotations

import urllib.request

import pytest

from app import admin

ADMIN_ENV = {"MODSYNC_ADMIN_TOKEN": "secret-admin"}


class FakeSender:
    """Records the request and answers with a canned status and body."""

    def __init__(self, status: int = 200, body: str = '{"changed": false}') -> None:
        self.status = status
        self.body = body
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request) -> tuple[int, str]:
        self.requests.append(request)
        return self.status, self.body


def test_reload_posts_to_local_api_with_admin_token() -> None:
    sender = FakeSender()

    body = admin.reload_manifest(ADMIN_ENV, send=sender)

    assert body == '{"changed": false}'
    (request,) = sender.requests
    assert request.full_url == "http://127.0.0.1:8080/api/reload"
    assert request.get_method() == "POST"
    assert request.get_header("X-admin-token") == "secret-admin"


def test_reload_reports_http_error_status_and_body() -> None:
    sender = FakeSender(status=401, body='{"detail": "Invalid admin token"}')

    with pytest.raises(admin.AdminError, match=r"returned HTTP 401: .*Invalid admin token"):
        admin.reload_manifest(ADMIN_ENV, send=sender)


def test_reload_requires_admin_token_before_sending() -> None:
    sender = FakeSender()

    with pytest.raises(admin.AdminError, match="MODSYNC_ADMIN_TOKEN is not set"):
        admin.reload_manifest({"MODSYNC_ADMIN_TOKEN": "  "}, send=sender)
    assert sender.requests == []


def test_invite_link_matches_client_format() -> None:
    env = {"MODSYNC_SERVER_URL": " https://mc.example.org/ ", "MODSYNC_CLIENT_TOKEN": "abc def"}

    assert admin.invite_link(env) == "modsync://connect?url=https%3A%2F%2Fmc.example.org&token=abc+def"


def test_invite_link_omits_empty_token() -> None:
    assert admin.invite_link({"MODSYNC_SERVER_URL": "http://10.0.0.1:8080"}) == (
        "modsync://connect?url=http%3A%2F%2F10.0.0.1%3A8080"
    )


def test_invite_link_rejects_placeholder_url() -> None:
    with pytest.raises(admin.AdminError, match="Invalid MODSYNC_SERVER_URL 'change_me_modsync_server_url'"):
        admin.invite_link({"MODSYNC_SERVER_URL": "change_me_modsync_server_url"})


def test_invite_link_requires_server_url() -> None:
    with pytest.raises(admin.AdminError, match="MODSYNC_SERVER_URL is not set"):
        admin.invite_link({})


def test_main_prints_invite_link(capsys: pytest.CaptureFixture[str]) -> None:
    code = admin.main(["invite-link"], env={"MODSYNC_SERVER_URL": "https://mc.example.org"})

    assert code == 0
    assert capsys.readouterr().out.strip() == "modsync://connect?url=https%3A%2F%2Fmc.example.org"


def test_main_reports_errors_on_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    code = admin.main(["reload"], env={})

    assert code == 1
    assert "ERROR: MODSYNC_ADMIN_TOKEN is not set" in capsys.readouterr().err


def test_reload_appends_lockfile_summary() -> None:
    sender = FakeSender(body='{"changed": true, "lockfile": {"summary": "modpack matches the lockfile"}}')

    body = admin.reload_manifest(ADMIN_ENV, send=sender)

    assert body.endswith("\nLockfile: modpack matches the lockfile")


def test_reload_conflict_reports_strict_lockfile_mismatch() -> None:
    sender = FakeSender(status=409, body='{"lockfile": {"summary": "modpack differs from the lockfile: 1 extra"}}')

    with pytest.raises(admin.AdminError, match="blocked \\(strict lockfile check\\): modpack differs"):
        admin.reload_manifest(ADMIN_ENV, send=sender)
