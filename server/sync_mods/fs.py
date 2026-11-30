"""Filesystem path resolution, hashing, ownership inheritance, and atomic writes."""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import IO

DEFAULT_DATA_DIR = Path("/data")
SERVER_CATEGORIES = ("server-client", "server-only")
HASH_CHUNK_SIZE = 1024 * 1024
SAFE_JAR_NAME_RE = re.compile(r"^[A-Za-z0-9._+-]+\.jar$")


def resolve_data_mods_dir(data_dir: str | Path | None = None) -> Path:
    """Resolve the runtime mods directory from explicit path, MC_DATA_DIR, or /data."""
    if data_dir is not None:
        raw_dir = str(data_dir).strip()
        if raw_dir:
            return Path(raw_dir) / "mods"
    env_data = os.environ.get("MC_DATA_DIR", "").strip()
    base_dir = Path(env_data) if env_data else DEFAULT_DATA_DIR
    return base_dir / "mods"


def sha256_file(path: Path) -> str:
    """Compute lowercase hex SHA-256 digest for path."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def collect_jars(directory: Path) -> dict[str, Path]:
    """Return regular non-symlink *.jar files in directory keyed by filename."""
    if not directory.is_dir():
        return {}
    return {
        entry.name: entry
        for entry in sorted(directory.iterdir(), key=lambda p: p.name)
        if not entry.is_symlink() and entry.is_file() and entry.suffix == ".jar"
    }


def resolve_target_ownership(data_mods_dir: Path) -> tuple[int | None, int | None]:
    """Resolve target uid/gid from data/mods or its nearest existing parent directory."""
    for candidate in (data_mods_dir, *data_mods_dir.parents):
        if candidate.exists():
            st = candidate.stat()
            return st.st_uid, st.st_gid
    return None, None


def atomic_write_stream(
    dst: Path,
    uid: int | None,
    gid: int | None,
    writer: Callable[[IO[bytes]], None],
) -> None:
    """Write dst atomically via sibling temp file, applying 0o644 and ownership if running as root."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            writer(handle)
        os.chmod(tmp_path, 0o644)
        if os.geteuid() == 0 and uid is not None and gid is not None:
            os.chown(tmp_path, uid, gid)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
