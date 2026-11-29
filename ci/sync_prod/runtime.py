"""Runtime code and configuration sync from git archive or local working tree."""

from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path, PurePosixPath

from .allowlist import EXCLUDED_PATH_PARTS, PROD_COMPOSE_SOURCE, map_allowlist_path
from .fs import atomic_write_bytes, run_git_bytes

DEFAULT_REF = "origin/main"


def _read_allowlisted_archive(
    archive_bytes: bytes,
    *,
    compose_source: str = PROD_COMPOSE_SOURCE,
) -> dict[PurePosixPath, tuple[bytes, int]]:
    """Extract allowlisted regular files and modes directly from a git archive tar stream."""
    entries: dict[PurePosixPath, tuple[bytes, int]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            rel_src = PurePosixPath(member.name.lstrip("./"))
            rel_dst = map_allowlist_path(rel_src, compose_source=compose_source)
            if rel_dst is None:
                continue
            stream = tar.extractfile(member)
            if stream is None:
                continue
            mode = 0o755 if (member.mode & 0o111) else 0o644
            entries[rel_dst] = (stream.read(), mode)
    return entries


def _read_allowlisted_local(
    repo_root: Path,
    *,
    compose_source: str = PROD_COMPOSE_SOURCE,
) -> dict[PurePosixPath, tuple[bytes, int]]:
    """Collect allowlisted regular files and modes directly from the local working tree."""
    entries: dict[PurePosixPath, tuple[bytes, int]] = {}
    for dirpath, dirnames, filenames in os.walk(repo_root, followlinks=False):
        dirnames[:] = sorted(
            name for name in dirnames if name not in EXCLUDED_PATH_PARTS and not (Path(dirpath) / name).is_symlink()
        )
        current_dir = Path(dirpath)
        for filename in sorted(filenames):
            src_path = current_dir / filename
            if src_path.is_symlink() or not src_path.is_file():
                continue
            rel_src = PurePosixPath(src_path.relative_to(repo_root).as_posix())
            rel_dst = map_allowlist_path(rel_src, compose_source=compose_source)
            if rel_dst is None:
                continue
            mode = 0o755 if (src_path.stat().st_mode & 0o111) else 0o644
            entries[rel_dst] = (src_path.read_bytes(), mode)
    return entries


def _validate_init_state(prod_dir: Path, *, init: bool) -> Path:
    deployed_commit_file = prod_dir / ".deployed-commit"
    if init and deployed_commit_file.exists():
        raise RuntimeError(
            f"Refusing --init: {deployed_commit_file} already exists. Run without --init to update."
        )
    if not init and not deployed_commit_file.is_file():
        raise RuntimeError(
            f"Missing {deployed_commit_file}. Run with --init first to initialize {prod_dir}."
        )
    return deployed_commit_file


def _ensure_runtime_dirs(runtime_dir: Path) -> None:
    # Create stable container build context roots inside runtime/.
    for path in (
        runtime_dir,
        runtime_dir / "mc-server",
        runtime_dir / "mc-server" / "mods",
        runtime_dir / "modsync_api",
    ):
        path.mkdir(parents=True, exist_ok=True)
        os.chmod(path, 0o755)


def _apply_runtime_entries(
    runtime_dir: Path,
    entries: dict[PurePosixPath, tuple[bytes, int]],
    *,
    dry_run: bool,
) -> tuple[int, int, int]:
    added = 0
    updated = 0
    unchanged = 0

    for rel_dst, (new_bytes, mode) in sorted(entries.items()):
        dst_path = runtime_dir / rel_dst
        if dst_path.is_file() and not dst_path.is_symlink():
            same_bytes = dst_path.read_bytes() == new_bytes
            same_mode = (dst_path.stat().st_mode & 0o777) == mode
            if same_bytes and same_mode:
                unchanged += 1
                continue
            updated += 1
        else:
            added += 1

        if not dry_run:
            if dst_path.is_symlink():
                dst_path.unlink()
            atomic_write_bytes(dst_path, new_bytes, mode)

    return added, updated, unchanged


def _prune_runtime_subtrees(
    runtime_dir: Path,
    desired_keys: set[PurePosixPath],
    *,
    dry_run: bool,
) -> tuple[int, int]:
    pruned_files = 0
    pruned_dirs = 0

    for subtree_name in ("mc-server", "modsync_api", "mods", "sync_mods", "sync_mod_configurations"):
        subtree_root = runtime_dir / subtree_name
        if not subtree_root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(subtree_root, topdown=False, followlinks=False):
            current_dir = Path(dirpath)
            for filename in filenames:
                file_path = current_dir / filename
                rel_file = PurePosixPath(file_path.relative_to(runtime_dir).as_posix())
                if rel_file not in desired_keys:
                    pruned_files += 1
                    if not dry_run:
                        file_path.unlink()
            for dirname in dirnames:
                child_dir = current_dir / dirname
                if child_dir.is_symlink():
                    pruned_files += 1
                    if not dry_run:
                        child_dir.unlink()
                    continue
                rel_dir = PurePosixPath(child_dir.relative_to(runtime_dir).as_posix())
                has_desired = any(
                    key.parts[: len(rel_dir.parts)] == rel_dir.parts for key in desired_keys
                )
                if not has_desired or (not dry_run and not any(child_dir.iterdir())):
                    pruned_dirs += 1
                    if not dry_run:
                        child_dir.rmdir()
            if current_dir == subtree_root and not dry_run and not any(current_dir.iterdir()):
                pruned_dirs += 1
                current_dir.rmdir()

    return pruned_files, pruned_dirs


def sync_runtime(
    repo_root: Path,
    prod_dir: Path,
    *,
    ref: str = DEFAULT_REF,
    source: str | None = None,
    compose_source: str = PROD_COMPOSE_SOURCE,
    init: bool = False,
    skip_fetch: bool = False,
    dry_run: bool = False,
) -> str:
    """Sync allowlisted runtime files from git:<ref> or local working tree into <prod-dir>/runtime/."""
    effective_source = f"git:{ref}" if source is None else source.strip()
    if effective_source == "local":
        entries = _read_allowlisted_local(repo_root, compose_source=compose_source)
        revision_label = "local"
        deployed_commit_file: Path | None = None
    elif effective_source.startswith("git:") and effective_source[4:].strip():
        git_ref = effective_source[4:].strip()
        deployed_commit_file = _validate_init_state(prod_dir, init=init)
        if not skip_fetch:
            run_git_bytes(repo_root, "fetch", "origin", "main")
        commit_sha = (
            run_git_bytes(repo_root, "rev-parse", "--verify", f"{git_ref}^{{commit}}").decode("utf-8").strip()
        )
        archive_bytes = run_git_bytes(repo_root, "archive", "--format=tar", commit_sha)
        entries = _read_allowlisted_archive(archive_bytes, compose_source=compose_source)
        revision_label = commit_sha
    else:
        raise ValueError(
            f"Unsupported --source value {effective_source!r}; expected 'local' or 'git:<ref>'."
        )

    if PurePosixPath("docker-compose.yml") not in entries:
        raise RuntimeError(f"Source {effective_source} ({revision_label}) does not contain {compose_source}.")

    runtime_dir = prod_dir / "runtime"
    if not dry_run:
        _ensure_runtime_dirs(runtime_dir)

    added, updated, unchanged = _apply_runtime_entries(runtime_dir, entries, dry_run=dry_run)
    pruned_files, pruned_dirs = _prune_runtime_subtrees(runtime_dir, set(entries.keys()), dry_run=dry_run)

    if not dry_run and deployed_commit_file is not None:
        atomic_write_bytes(deployed_commit_file, f"{revision_label}\n".encode(), 0o644)

    prefix = "[DRY-RUN] " if dry_run else ""
    short_rev = revision_label[:12] if revision_label != "local" else "local"
    print(
        f"{prefix}Runtime sync ({short_rev}): "
        f"{added} added, {updated} updated, {unchanged} unchanged, "
        f"{pruned_files} file(s) pruned, {pruned_dirs} dir(s) pruned."
    )
    return revision_label
