"""Filesystem guards, Minecraft path validation, atomic placement, and pruning helpers."""

from __future__ import annotations

import contextlib
import hashlib
import os
import re
import stat
import tempfile
from collections.abc import Iterable, Mapping
from pathlib import Path, PurePosixPath

DEFAULT_FORBIDDEN_SUFFIXES: tuple[str, ...] = (
    ".jar",
    ".db",
    ".sqlite",
    ".log",
    ".gz",
    ".zip",
    ".tar",
    ".tgz",
    ".bak",
    ".tmp",
    ".lock",
)

NAMESPACE_RE = re.compile(r"^[a-z0-9_.-]+$")
LOWERCASE_DATA_PATH_RE = re.compile(r"^[a-z0-9_./-]+$")
ALLOWED_ROOT_FILES: frozenset[str] = frozenset({"pack.mcmeta", "pack.png"})


def sha256_bytes(data: bytes) -> str:
    """Return the lowercase SHA-256 hex digest of `data`."""
    return hashlib.sha256(data).hexdigest()


def resolve_data_dir(server_root: Path) -> Path:
    """Resolve the Minecraft runtime data directory for container or local dev layouts."""
    env_dir = os.environ.get("MC_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if (server_root / "data").is_dir():
        return server_root / "data"
    env_local_dir = os.environ.get("MC_LOCAL_DIR", "").strip()
    if env_local_dir:
        return Path(env_local_dir) / "data"
    if server_root.name == "server":
        return server_root.parent / "deploy" / "local" / "data"
    return server_root / "data"


def resolve_world_datapacks_dir(data_dir: Path, world_name: str | None = None) -> Path:
    """Resolve `<data_dir>/<world>/datapacks` honoring `LEVEL` when `world_name` is omitted."""
    resolved_world = (
        world_name.strip()
        if world_name is not None
        else (os.environ.get("LEVEL", "").strip() or "world")
    )
    if not resolved_world or "/" in resolved_world or "\\" in resolved_world or resolved_world in {".", ".."}:
        raise ValueError(f"Invalid world directory name: {resolved_world!r}")
    return data_dir / resolved_world / "datapacks"


def validate_datapack_rel_path(rel_path: str) -> list[str]:
    """Validate a relative file path inside a Minecraft 1.20.1 datapack."""
    errors: list[str] = []
    if not rel_path or rel_path.startswith("/") or "\\" in rel_path:
        return [
            f"Invalid datapack relative path {rel_path!r} "
            "(must be a non-empty POSIX relative path without backslashes)."
        ]

    posix = PurePosixPath(rel_path)
    parts = posix.parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        return [
            f"Unsafe datapack relative path {rel_path!r} "
            "(path traversal segments are forbidden)."
        ]

    if len(parts) == 1:
        if parts[0] not in ALLOWED_ROOT_FILES:
            errors.append(
                f"Unexpected root-level datapack file {rel_path!r} "
                f"(allowed root files: {', '.join(sorted(ALLOWED_ROOT_FILES))}; "
                "all other files must live under data/<namespace>/...)."
            )
        return errors

    if parts[0] != "data":
        errors.append(
            f"Datapack file {rel_path!r} must live under 'data/<namespace>/...' "
            "(only pack.mcmeta, pack.png, and data/ entries belong in a server datapack)."
        )
        return errors

    if len(parts) < 3:
        errors.append(
            f"Datapack file {rel_path!r} must include a namespace and file path under 'data/<namespace>/'."
        )
        return errors

    namespace = parts[1]
    if not NAMESPACE_RE.match(namespace):
        errors.append(
            f"Datapack namespace {namespace!r} in {rel_path!r} must match "
            f"'{NAMESPACE_RE.pattern}' (Minecraft 1.20.1 rejects uppercase or invalid namespaces)."
        )

    subpath = "/".join(parts[2:])
    if not LOWERCASE_DATA_PATH_RE.match(subpath):
        errors.append(
            f"Datapack path {rel_path!r} contains invalid or uppercase characters "
            "(Minecraft 1.20.1 datapacks require strictly lowercase [a-z0-9_./-] paths under data/)."
        )

    return errors


def check_forbidden_entries(
    root_dir: Path,
    forbidden_names: Iterable[str] = (),
    forbidden_suffixes: Iterable[str] = DEFAULT_FORBIDDEN_SUFFIXES,
    *,
    suffix_label: str = "archive/runtime",
) -> list[str]:
    """Verify `root_dir` contains no symlinks, forbidden names, or forbidden suffixes."""
    errors: list[str] = []
    forbidden_name_set = set(forbidden_names)
    suffix_tuple = tuple(s.lower() for s in forbidden_suffixes)

    for name in sorted(forbidden_name_set):
        if (root_dir / name).exists() or (root_dir / name).is_symlink():
            errors.append(f"Forbidden file/directory present in datapack source: {name}")

    if not root_dir.is_dir():
        return errors

    for entry in sorted(root_dir.rglob("*")):
        rel = entry.relative_to(root_dir).as_posix()
        if entry.is_symlink():
            errors.append(f"Symlinks are forbidden in datapack source: {rel}")
            continue
        if entry.name in forbidden_name_set and rel != entry.name:
            errors.append(f"Forbidden file/directory present in datapack source: {rel}")
        if entry.is_file() and suffix_tuple and entry.name.lower().endswith(suffix_tuple):
            errors.append(f"Forbidden {suffix_label} file present in datapack source: {rel}")

    return errors


def collect_pack_files(pack_dir: Path) -> tuple[dict[str, Path], list[str]]:
    """Return `({rel_posix: path}, errors)` for all non-symlink files inside `pack_dir`."""
    files: dict[str, Path] = {}
    errors: list[str] = []
    for entry in sorted(pack_dir.rglob("*")):
        rel = entry.relative_to(pack_dir).as_posix()
        if entry.is_symlink():
            errors.append(f"Symlinks are forbidden in pack/: {rel}")
            continue
        if entry.is_file():
            files[rel] = entry
    return files, errors


def _nearest_existing_stat(path: Path) -> os.stat_result | None:
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate.stat()
    return None


def _ensure_parent_dirs(parent_dir: Path, owner_stat: os.stat_result | None) -> None:
    missing: list[Path] = []
    cur = parent_dir
    while not cur.exists():
        missing.append(cur)
        if cur.parent == cur:
            break
        cur = cur.parent
    for directory in reversed(missing):
        directory.mkdir(exist_ok=True)
        if owner_stat is not None and hasattr(os, "chown"):
            with contextlib.suppress(PermissionError):
                os.chown(directory, owner_stat.st_uid, owner_stat.st_gid)


def atomic_write_bytes(
    target_path: Path, data: bytes, default_mode: int = 0o664
) -> None:
    """Atomically write `data` to `target_path`, preserving or inheriting UID/GID and mode."""
    target_stat = target_path.stat() if target_path.exists() else None
    owner_stat = target_stat or _nearest_existing_stat(target_path.parent)
    _ensure_parent_dirs(target_path.parent, owner_stat)
    mode = stat.S_IMODE(target_stat.st_mode) if target_stat else default_mode

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target_path.name}.",
        suffix=".tmp",
        dir=str(target_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_path, mode)
        if owner_stat is not None and hasattr(os, "chown"):
            with contextlib.suppress(PermissionError):
                os.chown(tmp_path, owner_stat.st_uid, owner_stat.st_gid)
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def sync_datapack_directory(
    target_pack_dir: Path,
    rendered_files: Mapping[str, bytes],
    dry_run: bool,
    default_mode: int = 0o664,
) -> tuple[int, int, int]:
    """Atomically sync `rendered_files` into `target_pack_dir` and prune stale files.

    Returns `(changed, unchanged, pruned)`.
    """
    if target_pack_dir.is_symlink():
        raise ValueError(
            f"Refusing to sync into symlinked datapack target: {target_pack_dir}"
        )

    changed = 0
    unchanged = 0
    pruned = 0

    expected_rels = set(rendered_files.keys())

    for rel in sorted(expected_rels):
        dst_path = target_pack_dir / rel
        if dst_path.is_symlink():
            raise ValueError(
                f"Refusing to overwrite symlink inside target datapack: {dst_path}"
            )
        src_bytes = rendered_files[rel]
        if (
            dst_path.exists()
            and dst_path.is_file()
            and sha256_bytes(src_bytes) == sha256_bytes(dst_path.read_bytes())
        ):
            unchanged += 1
            continue

        action = "Would update (datapack)" if dry_run else "Updated (datapack)"
        print(f"  [{action}] {rel}")
        if not dry_run:
            atomic_write_bytes(dst_path, src_bytes, default_mode=default_mode)
        changed += 1

    if target_pack_dir.is_dir():
        existing_entries = sorted(target_pack_dir.rglob("*"), reverse=True)
        for entry in existing_entries:
            rel = entry.relative_to(target_pack_dir).as_posix()
            if entry.is_symlink():
                raise ValueError(
                    f"Refusing to prune symlink inside target datapack: {entry}"
                )
            if entry.is_file() and rel not in expected_rels:
                action = "Would prune (stale)" if dry_run else "Pruned (stale)"
                print(f"  [{action}] {rel}")
                if not dry_run:
                    entry.unlink()
                pruned += 1
            elif entry.is_dir() and not dry_run:
                with contextlib.suppress(OSError):
                    entry.rmdir()

    return changed, unchanged, pruned
