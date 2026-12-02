"""Admin CLI run inside the modsync-api container: `python -m app.admin <command>`.

It reads the container's own environment (MODSYNC_ADMIN_TOKEN, MODSYNC_CLIENT_TOKEN,
MODSYNC_SERVER_URL), so the host never has to parse .env or handle tokens. Every
environment gets the same commands through the image: `docker compose exec modsync-api ...`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from urllib.parse import urlencode, urlparse

LOCAL_API_URL = "http://127.0.0.1:8080"
INVITE_URL_SCHEME = "modsync"
HTTP_URL_SCHEMES = frozenset({"http", "https"})
HTTP_TIMEOUT_SECONDS = 10.0
HTTP_CONFLICT = 409

Sender = Callable[[urllib.request.Request], tuple[int, str]]


class AdminError(Exception):
    """A command failed with a message meant for the operator."""


def _urllib_send(request: urllib.request.Request) -> tuple[int, str]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace").strip()
    except urllib.error.URLError as exc:
        raise AdminError(f"{request.full_url} is unreachable: {exc.reason}") from exc


def build_invite_url(server_url: str, client_token: str = "") -> str:
    """Build the modsync://connect?... invite URI (same format as the desktop client's builder)."""
    normalized = server_url.strip().rstrip("/")
    parsed = urlparse(normalized)
    if parsed.scheme not in HTTP_URL_SCHEMES or not parsed.netloc:
        raise AdminError(f"Invalid MODSYNC_SERVER_URL {server_url!r} (expected https://... or http://...).")
    params = {"url": normalized}
    token = client_token.strip()
    if token:
        params["token"] = token
    return f"{INVITE_URL_SCHEME}://connect?{urlencode(params)}"


def invite_link(env: Mapping[str, str]) -> str:
    """Return the invite link for this server from MODSYNC_SERVER_URL and MODSYNC_CLIENT_TOKEN."""
    server_url = env.get("MODSYNC_SERVER_URL", "").strip()
    if not server_url:
        raise AdminError("MODSYNC_SERVER_URL is not set in the modsync-api container.")
    return build_invite_url(server_url, env.get("MODSYNC_CLIENT_TOKEN", ""))


def reload_manifest(env: Mapping[str, str], *, base_url: str = LOCAL_API_URL, send: Sender = _urllib_send) -> str:
    """POST /api/reload to this container's API and return the response body."""
    token = env.get("MODSYNC_ADMIN_TOKEN", "").strip()
    if not token:
        raise AdminError("MODSYNC_ADMIN_TOKEN is not set in the modsync-api container.")
    request = urllib.request.Request(
        f"{base_url}/api/reload",
        data=b"",
        method="POST",
        headers={"X-Admin-Token": token, "User-Agent": "modsync-admin/1.0"},
    )
    status, body = send(request)
    lockfile_summary = _lockfile_summary(body)
    if status == HTTP_CONFLICT and lockfile_summary:
        raise AdminError(f"Reloaded, but mods are blocked (strict lockfile check): {lockfile_summary}")
    if not 200 <= status < 300:
        raise AdminError(f"POST {request.full_url} returned HTTP {status}: {body}")
    return f"{body}\nLockfile: {lockfile_summary}" if lockfile_summary else body


def _lockfile_summary(body: str) -> str:
    try:
        data = json.loads(body)
    except ValueError:
        return ""
    lockfile = data.get("lockfile") if isinstance(data, dict) else None
    summary = lockfile.get("summary") if isinstance(lockfile, dict) else None
    return summary if isinstance(summary, str) else ""


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.admin", description="modsync-api admin commands.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("reload", help="Re-read the modpack directory and notify clients if it changed.")
    subparsers.add_parser("invite-link", help="Print the modsync:// invite link for players.")
    args = parser.parse_args(argv)
    source_env = os.environ if env is None else env

    try:
        if args.command == "reload":
            print(f"Reloaded modsync-api: {reload_manifest(source_env) or 'ok'}")
        else:
            print(invite_link(source_env))
    except AdminError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
