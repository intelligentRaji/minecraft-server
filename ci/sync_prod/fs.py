"""Filesystem, atomic copy, hashing, and env parsing helpers for sync_prod."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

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


def atomic_copy_file(src: Path, dst: Path, mode: int) -> None:
    """Atomically copy file src to dst with the given permission mode."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle, src.open("rb") as src_handle:
            shutil.copyfileobj(src_handle, handle)
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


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
