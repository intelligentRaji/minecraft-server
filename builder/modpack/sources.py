"""Local filesystem hashing and atomic verified jar copying for modpack.lock.json."""

from __future__ import annotations

import hashlib
import os
import tempfile
from pathlib import Path

HASH_CHUNK_SIZE = 1024 * 1024


def compute_file_sha256_and_size(path: Path) -> tuple[str, int]:
    """Compute (sha256_hex, byte_size) for path in one streaming pass."""
    sha256 = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_SIZE):
            sha256.update(chunk)
            total += len(chunk)
    return sha256.hexdigest(), total


def verify_source_jar(src_path: Path, *, expected_sha256: str, expected_size: int) -> None:
    """Ensure a source jar exists as a regular non-symlink file and matches expected digests."""
    if src_path.is_symlink():
        raise ValueError(f"Symlinked source jar is forbidden: {src_path}")
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing required jar in assets directory: {src_path}")
    actual_sha256, actual_size = compute_file_sha256_and_size(src_path)
    if actual_size != expected_size or actual_sha256 != expected_sha256:
        raise ValueError(
            f"Digest mismatch for asset jar {src_path}: expected size={expected_size} sha256={expected_sha256}, "
            f"got size={actual_size} sha256={actual_sha256}"
        )


def atomic_copy_verified_jar(
    src_path: Path,
    dest_path: Path,
    *,
    expected_sha256: str | None = None,
    expected_size: int | None = None,
    mode: int = 0o644,
) -> None:
    """Atomically copy src_path into dest_path while verifying optional sha256 and byte size."""
    if src_path.is_symlink():
        raise ValueError(f"Symlinked source jar is forbidden: {src_path}")
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing source jar: {src_path}")

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest_path.parent, prefix=f".{dest_path.name}.")
    tmp_path = Path(tmp_name)
    sha256 = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as out_handle, src_path.open("rb") as in_handle:
            while chunk := in_handle.read(HASH_CHUNK_SIZE):
                out_handle.write(chunk)
                sha256.update(chunk)
                total += len(chunk)

        if expected_size is not None and total != expected_size:
            raise ValueError(
                f"Size mismatch copying {src_path} -> {dest_path}: expected {expected_size}, got {total}"
            )
        if expected_sha256 is not None and sha256.hexdigest() != expected_sha256:
            raise ValueError(
                f"SHA-256 mismatch copying {src_path} -> {dest_path}: "
                f"expected {expected_sha256}, got {sha256.hexdigest()}"
            )

        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dest_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
