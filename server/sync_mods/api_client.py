"""ModSync API client helpers for server mod manifest, jar downloads, health, and reloads."""

from __future__ import annotations

import hashlib
import json
import re
import urllib.request
from http.client import HTTPResponse
from pathlib import Path
from typing import IO

from .fs import HASH_CHUNK_SIZE, SAFE_JAR_NAME_RE, SERVER_CATEGORIES, atomic_write_stream

HTTP_TIMEOUT_SECONDS = 5.0
DOWNLOAD_TIMEOUT_SECONDS = 30.0
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def open_url(req: urllib.request.Request, *, timeout: float) -> HTTPResponse:
    """Open URL bypassing environment HTTP proxy settings for container-internal calls."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return opener.open(req, timeout=timeout)


def check_modsync_health(base_url: str) -> None:
    """Verify modsync-api /health returns HTTP 200."""
    health_url = f"{base_url.rstrip('/')}/health"
    req = urllib.request.Request(health_url, method="GET")
    with open_url(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        if resp.status != 200:
            raise RuntimeError(f"modsync-api healthcheck returned HTTP {resp.status}")


def trigger_modsync_reload(base_url: str, admin_token: str) -> dict[str, object]:
    """Notify modsync-api POST /api/reload using X-Admin-Token."""
    if not admin_token:
        raise RuntimeError("MODSYNC_ADMIN_TOKEN is required to notify modsync-api /api/reload")
    reload_url = f"{base_url.rstrip('/')}/api/reload"
    req = urllib.request.Request(
        reload_url,
        data=b"",
        method="POST",
        headers={
            "User-Agent": "mc-sync-mods/1.0",
            "X-Admin-Token": admin_token,
        },
    )
    with open_url(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_server_manifest(base_url: str, admin_token: str) -> dict[str, tuple[str, str, int]]:
    """Fetch and validate server-client + server-only manifest from /api/admin/server-manifest."""
    if not admin_token:
        raise RuntimeError("MODSYNC_ADMIN_TOKEN is required to fetch server manifest from modsync-api")
    manifest_url = f"{base_url.rstrip('/')}/api/admin/server-manifest"
    req = urllib.request.Request(
        manifest_url,
        method="GET",
        headers={
            "User-Agent": "mc-sync-mods/1.0",
            "X-Admin-Token": admin_token,
        },
    )
    with open_url(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    mods = payload.get("mods")
    if not isinstance(mods, list):
        raise RuntimeError("Invalid /api/admin/server-manifest response: missing 'mods' list")

    desired: dict[str, tuple[str, str, int]] = {}
    for entry in mods:
        if not isinstance(entry, dict):
            raise RuntimeError("Invalid mod entry in /api/admin/server-manifest")
        category = str(entry.get("category", ""))
        filename = str(entry.get("filename", ""))
        sha256 = str(entry.get("sha256", "")).lower()
        size = entry.get("size")
        rel_url = str(entry.get("url", ""))

        if category not in SERVER_CATEGORIES:
            raise RuntimeError(f"Unexpected server mod category {category!r} in server manifest")
        if not SAFE_JAR_NAME_RE.fullmatch(filename):
            raise RuntimeError(f"Unsafe server mod filename {filename!r} in server manifest")
        if not SHA256_HEX_RE.fullmatch(sha256):
            raise RuntimeError(f"Invalid sha256 for {filename!r} in server manifest")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise RuntimeError(f"Invalid size for {filename!r} in server manifest")
        if not rel_url.startswith("/api/admin/mods/"):
            raise RuntimeError(f"Invalid download URL {rel_url!r} for {filename!r} in server manifest")
        if filename in desired:
            raise RuntimeError(f"Duplicate server mod filename across categories: {filename}")

        desired[filename] = (f"{base_url.rstrip('/')}{rel_url}", sha256, size)
    return desired


def atomic_download_jar(
    url: str,
    admin_token: str,
    dst: Path,
    expected_sha256: str,
    expected_size: int,
    uid: int | None,
    gid: int | None,
) -> None:
    """Download a jar from modsync-api, verify exact size and SHA-256, and install atomically."""
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "User-Agent": "mc-sync-mods/1.0",
            "X-Admin-Token": admin_token,
        },
    )

    def _download(handle: IO[bytes]) -> None:
        digest = hashlib.sha256()
        total = 0
        with open_url(req, timeout=DOWNLOAD_TIMEOUT_SECONDS) as resp:
            while chunk := resp.read(HASH_CHUNK_SIZE):
                handle.write(chunk)
                digest.update(chunk)
                total += len(chunk)
        if total != expected_size:
            raise RuntimeError(
                f"Downloaded size mismatch for {dst.name}: expected {expected_size} bytes, got {total}"
            )
        actual_sha = digest.hexdigest()
        if actual_sha != expected_sha256:
            raise RuntimeError(
                f"Downloaded SHA-256 mismatch for {dst.name}: expected {expected_sha256}, got {actual_sha}"
            )

    atomic_write_stream(dst, uid, gid, _download)
