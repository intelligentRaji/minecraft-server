"""CLI entry point for modpack.lock.json check, generate, and sync commands."""

from __future__ import annotations

import argparse
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .reconcile import generate_lockfile, stage_assets_from_dir, sync_modpack_from_lock
from .schema import ALL_CATEGORIES, DEFAULT_LOCK_FILENAME, dump_lockfile, load_lockfile

DEFAULT_RELOAD_URL = "http://127.0.0.1:8080/api/reload"


def _find_repo_root() -> Path:
    origin = Path(__file__).resolve().parent
    for candidate in (origin, *origin.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "mods").is_dir():
            return candidate
    return Path.cwd()


def _default_modpack_dir(repo_root: Path, env_var: str, fallback_rel: Path, *, subdir: str) -> Path:
    raw = os.environ.get(env_var, "").strip()
    if raw:
        return Path(raw) / subdir
    return repo_root / fallback_rel


def _parse_categories(raw: str | None) -> tuple[str, ...]:
    if raw is None:
        return ALL_CATEGORIES
    items = [part.strip() for part in raw.split(",") if part.strip()]
    if not items:
        raise ValueError("Invalid --categories: at least one category is required.")
    unknown = [cat for cat in items if cat not in ALL_CATEGORIES]
    if unknown:
        raise ValueError(f"Unknown category/categories {unknown!r}; expected a subset of {', '.join(ALL_CATEGORIES)}.")
    return tuple(dict.fromkeys(items))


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


def _trigger_reload(env_file: Path, reload_url: str) -> str:
    token = os.environ.get("MODSYNC_ADMIN_TOKEN", "").strip() or _read_env_value(env_file, "MODSYNC_ADMIN_TOKEN")
    if not token:
        raise RuntimeError(f"MODSYNC_ADMIN_TOKEN not found in environment or {env_file}")
    req = urllib.request.Request(
        reload_url,
        data=b"",
        method="POST",
        headers={"User-Agent": "minecraft-server-modpack-lock/1.0", "X-Admin-Token": token},
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=5.0) as resp:
            return resp.read().decode("utf-8", errors="replace").strip()
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"POST {reload_url} failed with HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"POST {reload_url} failed: {exc.reason}") from exc


def parse_args(argv: list[str] | None = None, repo_root: Path | None = None) -> argparse.Namespace:
    root = _find_repo_root() if repo_root is None else repo_root
    parser = argparse.ArgumentParser(prog="python3 -m ci modpack", description="Manage and sync modpack.lock.json.")
    subparsers = parser.add_subparsers(dest="subcommand", required=True)

    check_cmd = subparsers.add_parser("check", help="Validate modpack.lock.json schema and invariants.")
    check_cmd.add_argument("--lock", type=Path, default=root / DEFAULT_LOCK_FILENAME)
    check_cmd.add_argument(
        "--if-present",
        action="store_true",
        help="Exit 0 when --lock does not exist instead of failing.",
    )

    sync_cmd = subparsers.add_parser(
        "sync",
        help="Reconcile a modpack directory from assets/ matching modpack.lock.json.",
    )
    sync_cmd.add_argument("--lock", type=Path, default=root / DEFAULT_LOCK_FILENAME)
    sync_cmd.add_argument(
        "--modpack-dir",
        type=Path,
        default=_default_modpack_dir(root, "MC_PROD_DIR", Path("deploy/prod/modpack"), subdir="modpack"),
    )
    sync_cmd.add_argument(
        "--assets-dir",
        type=Path,
        default=_default_modpack_dir(root, "MC_ASSETS_DIR", Path("assets/mods"), subdir="mods"),
    )
    sync_cmd.add_argument("--categories", default=None)
    sync_cmd.add_argument("--dry-run", action="store_true")
    sync_cmd.add_argument("--reload", action="store_true")
    sync_cmd.add_argument("--reload-url", default=DEFAULT_RELOAD_URL)
    sync_cmd.add_argument("--env-file", type=Path, default=None)

    gen_cmd = subparsers.add_parser(
        "generate",
        help="Generate modpack.lock.json from local assets/mods/ (or stage from --from-dir).",
    )
    gen_cmd.add_argument(
        "--assets-dir",
        type=Path,
        default=_default_modpack_dir(root, "MC_ASSETS_DIR", Path("assets/mods"), subdir="mods"),
    )
    gen_cmd.add_argument(
        "--from-dir",
        type=Path,
        default=None,
        help="Optional source modpack directory (e.g. deploy/local/modpack) to mirror into --assets-dir first.",
    )
    gen_cmd.add_argument("--lock", type=Path, default=root / DEFAULT_LOCK_FILENAME)
    gen_cmd.add_argument("--dry-run", action="store_true")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, repo_root: Path | None = None) -> int:
    root = _find_repo_root() if repo_root is None else repo_root
    args = parse_args(argv, repo_root=root)

    try:
        if args.subcommand == "check":
            if args.if_present and not args.lock.is_file():
                print(f"[SKIP] {args.lock} not found; skipping modpack.lock check.")
                return 0
            lock = load_lockfile(args.lock)
            print(f"[OK] {args.lock}: schema_version={lock.schema_version}, {len(lock.mods)} mod(s) verified.")
            return 0

        if args.subcommand == "sync":
            lock = load_lockfile(args.lock)
            categories = _parse_categories(args.categories)
            modpack_dir = args.modpack_dir.resolve()
            assets_dir = args.assets_dir.resolve()
            mode = "DRY-RUN" if args.dry_run else "SYNC"
            print(f"=== [{mode}] Reconciling {modpack_dir} from {assets_dir} ({args.lock}) ===")
            changed_cats, updated, removed, unchanged = sync_modpack_from_lock(
                lock,
                modpack_dir,
                assets_dir,
                categories=categories,
                dry_run=args.dry_run,
            )
            print(
                f"=== [{mode}] Modpack ({', '.join(categories)}): "
                f"{updated} updated, {removed} removed, {unchanged} unchanged ==="
            )
            if args.reload:
                env_file = args.env_file if args.env_file is not None else (modpack_dir.parent / ".env")
                if args.dry_run:
                    print(f"[DRY-RUN] Would POST {args.reload_url} (changed categories: {sorted(changed_cats)})")
                else:
                    resp_body = _trigger_reload(env_file, args.reload_url)
                    print(f"Reloaded modsync-api: {resp_body or 'ok'}")
            return 0

        if args.subcommand == "generate":
            assets_dir = args.assets_dir.resolve()
            if args.from_dir is not None:
                from_dir = args.from_dir.resolve()
                mode = "DRY-RUN" if args.dry_run else "STAGE"
                print(f"=== [{mode}] Staging jars {from_dir} -> {assets_dir} ===")
                staged, removed, unchanged = stage_assets_from_dir(
                    from_dir,
                    assets_dir,
                    dry_run=args.dry_run,
                )
                print(f"=== [{mode}] Assets: {staged} staged, {removed} removed, {unchanged} unchanged ===")
                scan_dir = from_dir if args.dry_run else assets_dir
            else:
                scan_dir = assets_dir

            lock = generate_lockfile(scan_dir)
            rendered = dump_lockfile(lock)
            if args.dry_run:
                print(f"[DRY-RUN] Would write {args.lock} with {len(lock.mods)} mod(s).")
            else:
                args.lock.parent.mkdir(parents=True, exist_ok=True)
                args.lock.write_text(rendered, encoding="utf-8")
                print(f"[OK] Wrote {args.lock} ({len(lock.mods)} mod(s)).")
            return 0
    except (FileNotFoundError, RuntimeError, ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    return 1
