"""Filesystem, atomic write, hashing, env parsing, and git helpers for sync_prod."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

HASH_CHUNK_SIZE = 1024 * 1024


def find_repo_root(start: Path | None = None) -> Path:
    """Locate the repository root containing pyproject.toml and server/mods/."""
    origin = Path(__file__).resolve().parent if start is None else start.resolve()
    for candidate in (origin, *origin.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "mods").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate repository root above {origin}")


def default_prod_dir(repo_root: Path) -> Path:
    """Resolve default production directory from MC_PROD_DIR or <repo>/deploy/prod."""
    env_val = os.environ.get("MC_PROD_DIR", "").strip()
    if env_val:
        return Path(env_val)
    return repo_root / "deploy" / "prod"


def default_source_modpack_dir(repo_root: Path) -> Path:
    """Resolve default source modpack directory from MC_DEV_DIR or <repo>/deploy/dev/modpack."""
    env_val = os.environ.get("MC_DEV_DIR", "").strip()
    if env_val:
        return Path(env_val) / "modpack"
    return repo_root / "deploy" / "dev" / "modpack"


def run_git_bytes(repo_root: Path, *args: str) -> bytes:
    """Execute a git command in repo_root and return raw stdout bytes."""
    result = subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)} failed (exit {result.returncode}): {stderr}")
    return result.stdout


def _atomic_write(dst: Path, mode: int, writer: Callable[[IO[bytes]], None]) -> None:
    """Atomically write dst via a sibling temp file, applying mode before replace."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            writer(handle)
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_bytes(dst: Path, data: bytes, mode: int) -> None:
    """Atomically write raw bytes to dst with the given permission mode."""

    def _write(handle: IO[bytes]) -> None:
        handle.write(data)

    _atomic_write(dst, mode, _write)


def atomic_copy_file(src: Path, dst: Path, mode: int) -> None:
    """Atomically copy file src to dst with the given permission mode."""

    def _copy(handle: IO[bytes]) -> None:
        with src.open("rb") as src_handle:
            shutil.copyfileobj(src_handle, handle)

    _atomic_write(dst, mode, _copy)


def sha256_file(path: Path) -> str:
    """Compute hex SHA-256 digest of path."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def read_env_value(env_file: Path, key: str) -> str:
    """Read a key from a .env file without expanding secrets across stdout."""
    if not env_file.is_file():
        return ""
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() != key:
            continue
        value = v.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        return value
    return ""
