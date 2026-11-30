"""Modrinth lookup and verified HTTP/Google Drive downloaders for modpack.lock.json."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
import urllib.request
from http.client import HTTPResponse
from pathlib import Path
from typing import cast
from urllib.parse import urlparse

from .schema import ALL_CATEGORIES, GDRIVE_ID_RE, LockedMod

HASH_CHUNK_SIZE = 1024 * 1024
MODRINTH_VERSION_FILES_URL = "https://api.modrinth.com/v2/version_files"
HTTP_TIMEOUT_SECONDS = 30.0
USER_AGENT = "minecraft-server-modpack-lock/1.0"


def _open_url(req: urllib.request.Request, *, timeout: float) -> HTTPResponse:
    host = urlparse(req.full_url).hostname or ""
    if host in {"127.0.0.1", "localhost", "::1"}:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return cast(HTTPResponse, opener.open(req, timeout=timeout))
    return cast(HTTPResponse, urllib.request.urlopen(req, timeout=timeout))


def compute_file_hashes(path: Path) -> tuple[str, str, int]:
    """Compute (sha256_hex, sha512_hex, byte_size) for path in one streaming pass."""
    sha256 = hashlib.sha256()
    sha512 = hashlib.sha512()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_SIZE):
            sha256.update(chunk)
            sha512.update(chunk)
            total += len(chunk)
    return sha256.hexdigest(), sha512.hexdigest(), total


def lookup_modrinth_by_sha512(
    sha512_hashes: list[str],
    *,
    batch_size: int = 100,
    endpoint: str | None = None,
) -> dict[str, dict[str, str]]:
    """Query Modrinth POST /v2/version_files in batches and map sha512 -> file metadata."""
    resolved: dict[str, dict[str, str]] = {}
    unique_hashes = sorted({h.lower() for h in sha512_hashes if h})
    if not unique_hashes:
        return resolved
    target_endpoint = MODRINTH_VERSION_FILES_URL if endpoint is None else endpoint

    for offset in range(0, len(unique_hashes), batch_size):
        batch = unique_hashes[offset : offset + batch_size]
        body = json.dumps({"hashes": batch, "algorithm": "sha512"}).encode("utf-8")
        req = urllib.request.Request(
            target_endpoint,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        with _open_url(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        if not isinstance(payload, dict):
            continue

        for req_hash, version_obj in payload.items():
            if not isinstance(version_obj, dict):
                continue
            files = version_obj.get("files")
            if not isinstance(files, list):
                continue
            matched_file = _pick_modrinth_file(files, str(req_hash).lower())
            if matched_file is None:
                continue
            raw_url = matched_file.get("url")
            if not isinstance(raw_url, str) or not raw_url.startswith("https://"):
                continue
            resolved[str(req_hash).lower()] = {
                "url": raw_url,
                "project_id": str(version_obj.get("project_id", "")),
                "version_id": str(version_obj.get("id", "")),
            }
    return resolved


def _pick_modrinth_file(files: list[object], target_sha512: str) -> dict[str, object] | None:
    for item in files:
        if not isinstance(item, dict):
            continue
        hashes = item.get("hashes")
        if isinstance(hashes, dict) and str(hashes.get("sha512", "")).lower() == target_sha512:
            return item
    return None


def _run_gdrive_json(gdrive_binary: str, args: list[str]) -> object:
    proc = subprocess.run([gdrive_binary, *args, "--json"], capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gdrive {' '.join(args)} failed: {proc.stderr.strip()}")
    raw = proc.stdout.strip()
    return json.loads(raw) if raw else []


def _find_folder_id(gdrive_binary: str, name: str, parent_id: str | None = None) -> str | None:
    args = ["readonly", "search", "--name-exact", name, "--type", "folder"]
    if parent_id:
        args.extend(["--parent-id", parent_id])
    results = _run_gdrive_json(gdrive_binary, args)
    if isinstance(results, list):
        for item in results:
            if isinstance(item, dict) and item.get("name") == name and isinstance(item.get("id"), str):
                return item["id"]
    return None


def lookup_gdrive_folder_files(
    categories: tuple[str, ...] = ALL_CATEGORIES,
    *,
    gdrive_binary: str = "gdrive",
) -> dict[tuple[str, str], str]:
    """Resolve (category, filename) -> file_id from Drive minecraft-server/mods/<category>/."""
    root_id = _find_folder_id(gdrive_binary, "minecraft-server")
    if root_id is None:
        return {}
    mods_id = _find_folder_id(gdrive_binary, "mods", parent_id=root_id)
    if mods_id is None:
        return {}

    mapping: dict[tuple[str, str], str] = {}
    for category in categories:
        cat_id = _find_folder_id(gdrive_binary, category, parent_id=mods_id)
        if cat_id is None:
            continue
        items = _run_gdrive_json(gdrive_binary, ["readonly", "ls", cat_id, "--max", "0"])
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            file_id = item.get("id")
            if (
                isinstance(name, str)
                and isinstance(file_id, str)
                and name.endswith(".jar")
                and GDRIVE_ID_RE.fullmatch(file_id)
                and (category, name) not in mapping
            ):
                mapping[(category, name)] = file_id
    return mapping


def _verify_and_commit_temp(tmp_path: Path, dst: Path, expected_sha256: str, expected_size: int) -> None:
    actual_sha256, _, actual_size = compute_file_hashes(tmp_path)
    if actual_size != expected_size:
        raise RuntimeError(
            f"Downloaded size mismatch for {dst.name}: expected {expected_size} bytes, got {actual_size}"
        )
    if actual_sha256 != expected_sha256:
        raise RuntimeError(
            f"Downloaded SHA-256 mismatch for {dst.name}: expected {expected_sha256}, got {actual_sha256}"
        )
    os.chmod(tmp_path, 0o644)
    os.replace(tmp_path, dst)


def download_verified_jar(
    entry: LockedMod,
    dst: Path,
    *,
    gdrive_binary: str = "gdrive",
) -> None:
    """Download entry into dst atomically, verifying exact size and SHA-256 digest."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        if entry.source == "modrinth":
            req = urllib.request.Request(entry.url, method="GET", headers={"User-Agent": USER_AGENT})
            with os.fdopen(fd, "wb") as handle, _open_url(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
                while chunk := resp.read(HASH_CHUNK_SIZE):
                    handle.write(chunk)
        elif entry.source == "gdrive":
            os.close(fd)
            proc = subprocess.run(
                [gdrive_binary, "readonly", "download", entry.file_id, "--out", str(tmp_path)],
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                raise RuntimeError(
                    f"gdrive download failed for {entry.filename} ({entry.file_id}): {proc.stderr.strip()}"
                )
        else:
            os.close(fd)
            raise ValueError(f"Unsupported download source {entry.source!r} for {entry.filename}")

        _verify_and_commit_temp(tmp_path, dst, entry.sha256, entry.size)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
