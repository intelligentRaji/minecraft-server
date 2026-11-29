"""CLI argument parsing and entry point for sync_prod."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .fs import default_prod_dir, default_source_modpack_dir, find_repo_root
from .modpack import parse_categories, promote_mods
from .reload import DEFAULT_RELOAD_URL, trigger_prod_reload
from .runtime import DEFAULT_REF, sync_runtime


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
        "--source",
        default=None,
        help="Runtime source selector: 'local' (working tree) or 'git:<ref>' (overrides --ref).",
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
                source=args.source,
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
