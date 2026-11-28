#!/usr/bin/env python3
"""Synchronize production runtime code/configs from git and promote modpack jars."""

from __future__ import annotations

import argparse
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath

ALL_CATEGORIES: tuple[str, ...] = ("server-client", "server-only", "client-only")
SERVER_CATEGORIES: frozenset[str] = frozenset({"server-client", "server-only"})
DEFAULT_REF = "origin/main"
DEFAULT_RELOAD_URL = "http://127.0.0.1:8080/api/reload"
HASH_CHUNK_SIZE = 1024 * 1024
HTTP_TIMEOUT_SECONDS = 5.0
EXCLUDED_PATH_PARTS: frozenset[str] = frozenset({"__pycache__", ".venv", ".agents", "tests", ".git"})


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


def parse_categories(raw: str | None) -> tuple[str, ...]:
    """Validate and normalize a comma-separated subset of modpack categories."""
    if raw is None:
        return ALL_CATEGORIES

    requested = [part.strip() for part in raw.split(",") if part.strip()]
    if not requested:
        raise ValueError("Invalid --categories: at least one category is required.")

    unknown = [cat for cat in requested if cat not in ALL_CATEGORIES]
    if unknown:
        raise ValueError(
            f"Unknown category/categories {unknown!r}; expected a subset of {', '.join(ALL_CATEGORIES)}."
        )

    selected = tuple(cat for cat in ALL_CATEGORIES if cat in requested)
    return selected


def map_allowlist_path(rel_path: PurePosixPath) -> PurePosixPath | None:
    """Map a git-archive relative path to its <prod-dir>/runtime/ target path, or None if excluded."""
    parts = rel_path.parts
    if not parts or ".." in parts or rel_path.is_absolute():
        return None
    if any(part in EXCLUDED_PATH_PARTS for part in parts):
        return None

    if rel_path == PurePosixPath("deploy/prod/docker-compose.prod.yml"):
        return PurePosixPath("docker-compose.yml")
    if rel_path == PurePosixPath("server/sync_mods.py"):
        return PurePosixPath("sync_mods.py")
    if rel_path == PurePosixPath("server/sync_mod_configurations.py"):
        return PurePosixPath("sync_mod_configurations.py")

    if len(parts) == 4 and parts[:3] == ("server", "mods", "_bridge") and parts[3].endswith(".py"):
        return PurePosixPath("mods/_bridge") / parts[3]

    if (
        len(parts) >= 4
        and parts[0] == "server"
        and parts[1] == "mods"
        and parts[2] not in ("_bridge", "__pycache__")
        and not parts[2].startswith(".")
    ):
        slug = parts[2]
        if len(parts) == 4 and parts[3] == "sync.py":
            return PurePosixPath("mods") / slug / "sync.py"
        if parts[3] == "configs" and len(parts) >= 5:
            return PurePosixPath("mods") / slug / "configs" / PurePosixPath(*parts[4:])
        return None

    if len(parts) >= 2 and parts[0] == "modsync_api":
        if len(parts) == 2 and parts[1] in ("Dockerfile", ".dockerignore", "pyproject.toml"):
            return PurePosixPath("modsync_api") / parts[1]
        if len(parts) >= 3 and parts[1] == "app" and rel_path.suffix not in (".pyc", ".pyo"):
            return PurePosixPath("modsync_api") / PurePosixPath(*parts[1:])
        return None

    return None


def _run_git(repo_root: Path, *args: str) -> bytes:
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


def _atomic_write_bytes(dst: Path, data: bytes, mode: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_copy_file(src: Path, dst: Path, mode: int) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}.")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as dst_handle, src.open("rb") as src_handle:
            shutil.copyfileobj(src_handle, dst_handle)
        os.chmod(tmp_path, mode)
        os.replace(tmp_path, dst)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(HASH_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _extract_allowlisted_archive(
    archive_bytes: bytes,
    staging_dir: Path,
) -> dict[PurePosixPath, tuple[Path, int]]:
    """Safely extract allowlisted files from a git archive tar stream into staging_dir."""
    staged: dict[PurePosixPath, tuple[Path, int]] = {}
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            rel_src = PurePosixPath(member.name.lstrip("./"))
            rel_dst = map_allowlist_path(rel_src)
            if rel_dst is None:
                continue
            stream = tar.extractfile(member)
            if stream is None:
                continue
            data = stream.read()
            staged_file = staging_dir / rel_dst
            staged_file.parent.mkdir(parents=True, exist_ok=True)
            staged_file.write_bytes(data)
            mode = 0o755 if (member.mode & 0o111) else 0o644
            os.chmod(staged_file, mode)
            staged[rel_dst] = (staged_file, mode)
    return staged


def sync_runtime(
    repo_root: Path,
    prod_dir: Path,
    *,
    ref: str = DEFAULT_REF,
    init: bool = False,
    skip_fetch: bool = False,
    dry_run: bool = False,
) -> str:
    """Sync allowlisted runtime files from git ref into <prod-dir>/runtime/."""
    deployed_commit_file = prod_dir / ".deployed-commit"
    if init and deployed_commit_file.exists():
        raise RuntimeError(
            f"Refusing --init: {deployed_commit_file} already exists. Run without --init to update."
        )
    if not init and not deployed_commit_file.is_file():
        raise RuntimeError(
            f"Missing {deployed_commit_file}. Run with --init first to initialize {prod_dir}."
        )

    if not skip_fetch:
        _run_git(repo_root, "fetch", "origin", "main")

    commit_sha = _run_git(repo_root, "rev-parse", "--verify", f"{ref}^{{commit}}").decode("utf-8").strip()
    archive_bytes = _run_git(repo_root, "archive", "--format=tar", commit_sha)

    runtime_dir = prod_dir / "runtime"
    with tempfile.TemporaryDirectory() as tmp:
        staged = _extract_allowlisted_archive(archive_bytes, Path(tmp))
        if PurePosixPath("docker-compose.yml") not in staged:
            raise RuntimeError(
                f"Ref {ref} ({commit_sha}) does not contain deploy/prod/docker-compose.prod.yml."
            )

        if not dry_run:
            runtime_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(runtime_dir, 0o755)
            # Create runtime/mods/ once and update it in-place so its inode stays stable.
            (runtime_dir / "mods").mkdir(parents=True, exist_ok=True)
            os.chmod(runtime_dir / "mods", 0o755)
            (runtime_dir / "modsync_api").mkdir(parents=True, exist_ok=True)
            os.chmod(runtime_dir / "modsync_api", 0o755)

        added = 0
        updated = 0
        unchanged = 0
        pruned_files = 0
        pruned_dirs = 0

        for rel_dst, (staged_file, mode) in sorted(staged.items()):
            dst_path = runtime_dir / rel_dst
            new_bytes = staged_file.read_bytes()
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
                _atomic_write_bytes(dst_path, new_bytes, mode)

        desired_keys = set(staged.keys())
        for subtree_name in ("mods", "modsync_api"):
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

        if not dry_run:
            _atomic_write_bytes(deployed_commit_file, f"{commit_sha}\n".encode(), 0o644)

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Runtime sync ({commit_sha[:12]}): "
        f"{added} added, {updated} updated, {unchanged} unchanged, "
        f"{pruned_files} file(s) pruned, {pruned_dirs} dir(s) pruned."
    )
    return commit_sha


def _read_env_value(env_file: Path, key: str) -> str:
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


def trigger_prod_reload(prod_dir: Path, reload_url: str = DEFAULT_RELOAD_URL) -> str:
    """POST /api/reload on production modsync-api using MODSYNC_ADMIN_TOKEN from <prod-dir>/.env."""
    env_file = prod_dir / ".env"
    token = _read_env_value(env_file, "MODSYNC_ADMIN_TOKEN")
    if not token:
        raise RuntimeError(f"MODSYNC_ADMIN_TOKEN not found or empty in {env_file}")

    req = urllib.request.Request(
        reload_url,
        data=b"",
        method="POST",
        headers={
            "User-Agent": "mc-sync-prod/1.0",
            "X-Admin-Token": token,
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            if resp.status < 200 or resp.status >= 300:
                raise RuntimeError(f"POST {reload_url} returned HTTP {resp.status}: {body}")
            return body
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"POST {reload_url} failed with HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"POST {reload_url} failed: {exc.reason}") from exc


def _collect_jars(directory: Path) -> dict[str, Path]:
    if not directory.is_dir():
        return {}
    return {
        entry.name: entry
        for entry in sorted(directory.iterdir(), key=lambda p: p.name)
        if entry.suffix == ".jar" and (entry.is_file() or entry.is_symlink())
    }


def promote_mods(
    repo_root: Path,
    prod_dir: Path,
    *,
    source_modpack_dir: Path | None = None,
    categories: tuple[str, ...] = ALL_CATEGORIES,
    dry_run: bool = False,
    reload_api: bool = False,
    reload_url: str = DEFAULT_RELOAD_URL,
) -> tuple[set[str], int, int, int]:
    """Mirror modpack jars from <repo>/deploy/dev/modpack/ into <prod-dir>/modpack/."""
    deployed_commit_file = prod_dir / ".deployed-commit"
    if not deployed_commit_file.is_file():
        raise RuntimeError(
            f"Missing {deployed_commit_file}. Run with --init first to initialize {prod_dir}."
        )

    src_modpack = default_source_modpack_dir(repo_root) if source_modpack_dir is None else source_modpack_dir
    if not src_modpack.is_dir():
        raise RuntimeError(f"Source modpack directory does not exist: {src_modpack}")
    dst_modpack = prod_dir / "modpack"

    if not dry_run:
        dst_modpack.mkdir(parents=True, exist_ok=True)
        os.chmod(dst_modpack, 0o755)

    changed_categories: set[str] = set()
    updated = 0
    removed = 0
    unchanged = 0

    for category in categories:
        src_cat = src_modpack / category
        dst_cat = dst_modpack / category
        if not dry_run:
            dst_cat.mkdir(parents=True, exist_ok=True)
            os.chmod(dst_cat, 0o755)

        src_jars = {
            name: path
            for name, path in _collect_jars(src_cat).items()
            if not path.is_symlink() and path.is_file()
        }
        dst_jars = _collect_jars(dst_cat)

        for name, src_jar in src_jars.items():
            dst_jar = dst_cat / name
            if (
                dst_jar.exists()
                and not dst_jar.is_symlink()
                and dst_jar.is_file()
                and dst_jar.stat().st_size == src_jar.stat().st_size
                and _sha256(dst_jar) == _sha256(src_jar)
            ):
                unchanged += 1
                if not dry_run and (dst_jar.stat().st_mode & 0o777) != 0o644:
                    os.chmod(dst_jar, 0o644)
                continue

            changed_categories.add(category)
            updated += 1
            if not dry_run:
                if dst_jar.is_symlink():
                    dst_jar.unlink()
                _atomic_copy_file(src_jar, dst_jar, 0o644)

        for name, dst_jar in dst_jars.items():
            if name not in src_jars:
                changed_categories.add(category)
                removed += 1
                if not dry_run:
                    dst_jar.unlink()

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Modpack promotion ({', '.join(categories)}): "
        f"{updated} added/updated, {removed} removed, {unchanged} unchanged."
    )

    server_changed = bool(changed_categories & SERVER_CATEGORIES)
    if server_changed:
        print(
            "WARNING: Server mods (server-client/server-only) changed. "
            "Run 'make prod-update' so mc-forge-server restarts and syncs data/mods/ before reloading modsync-api.",
            file=sys.stderr,
        )
        if reload_api:
            raise RuntimeError(
                "Refusing --reload because server-client or server-only mods changed; "
                "run 'make prod-update' to restart mc before reloading modsync-api."
            )
    elif reload_api:
        if dry_run:
            print(f"[DRY-RUN] Would POST {reload_url} using MODSYNC_ADMIN_TOKEN from {prod_dir / '.env'}.")
        else:
            resp_body = trigger_prod_reload(prod_dir, reload_url=reload_url)
            print(f"Reloaded modsync-api: {resp_body or 'ok'}")
    elif "client-only" in changed_categories:
        print("Client-only mods changed; run 'make reload ENV=prod' to refresh modsync-api without restarting mc.")

    if changed_categories:
        print(
            "Reminder: run Google Drive sync for production: "
            "python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/"
            "scripts/sync_mods_drive.py --env prod"
        )

    return changed_categories, updated, removed, unchanged


def parse_args(argv: list[str] | None = None, repo_root: Path | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    resolved_root = find_repo_root() if repo_root is None else repo_root
    parser = argparse.ArgumentParser(
        description="Sync production runtime from git and optionally promote modpack jars."
    )
    parser.add_argument(
        "--prod-dir",
        type=Path,
        default=default_prod_dir(resolved_root),
        help="Production deployment directory (default: MC_PROD_DIR or <repo>/deploy/prod).",
    )
    parser.add_argument(
        "--ref",
        default=DEFAULT_REF,
        help=f"Git ref to deploy runtime code/configs from (default: {DEFAULT_REF}).",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="Initialize an uninitialized production directory (requires .deployed-commit absent).",
    )
    parser.add_argument(
        "--skip-fetch",
        action="store_true",
        help="Skip 'git fetch origin main' before resolving --ref.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without modifying the production directory or calling /api/reload.",
    )
    parser.add_argument(
        "--promote-mods",
        action="store_true",
        help="Mirror modpack/*.jar from <repo>/deploy/dev/modpack/ into <prod-dir>/modpack/.",
    )
    parser.add_argument(
        "--source-modpack-dir",
        type=Path,
        default=default_source_modpack_dir(resolved_root),
        help="Source modpack directory for --promote-mods (default: $MC_DEV_DIR/modpack or <repo>/deploy/dev/modpack).",
    )
    parser.add_argument(
        "--categories",
        default=None,
        help="Comma-separated modpack categories for --promote-mods (server-client,server-only,client-only).",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="POST /api/reload to prod modsync-api (blocked if server-client or server-only mods changed).",
    )
    return parser.parse_args(argv)


def main(
    argv: list[str] | None = None,
    *,
    repo_root: Path | None = None,
    reload_url: str = DEFAULT_RELOAD_URL,
) -> int:
    """CLI entry point."""
    resolved_root = find_repo_root() if repo_root is None else repo_root
    args = parse_args(argv, repo_root=resolved_root)
    prod_dir = args.prod_dir.resolve()

    try:
        if args.categories is not None and not args.promote_mods:
            raise ValueError("--categories can only be used together with --promote-mods.")
        categories = parse_categories(args.categories)

        if args.init or not args.promote_mods:
            sync_runtime(
                resolved_root,
                prod_dir,
                ref=args.ref,
                init=args.init,
                skip_fetch=args.skip_fetch,
                dry_run=args.dry_run,
            )

        if args.promote_mods:
            promote_mods(
                resolved_root,
                prod_dir,
                source_modpack_dir=args.source_modpack_dir.resolve(),
                categories=categories,
                dry_run=args.dry_run,
                reload_api=args.reload,
                reload_url=reload_url,
            )
        elif args.reload:
            if args.dry_run:
                print(
                    f"[DRY-RUN] Would POST {reload_url} using MODSYNC_ADMIN_TOKEN from {prod_dir / '.env'}."
                )
            else:
                resp_body = trigger_prod_reload(prod_dir, reload_url=reload_url)
                print(f"Reloaded modsync-api: {resp_body or 'ok'}")
    except (RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
