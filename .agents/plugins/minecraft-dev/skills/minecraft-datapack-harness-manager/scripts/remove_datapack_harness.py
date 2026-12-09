#!/usr/bin/env python3
"""Remove one or more `server/datapacks/<slug>/` directories."""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path


def find_repo_root(start: Path) -> Path:
    """Walk upward from start to locate the repo root."""
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "datapacks").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate repo root above {start}")


REPO_ROOT = find_repo_root(Path(__file__).resolve().parent)
SERVER_ROOT = REPO_ROOT / "server"
DATAPACKS_DIR = SERVER_ROOT / "datapacks"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def remove_single_datapack(slug: str, *, dry_run: bool) -> int:
    """Validate slug and remove its `server/datapacks/<slug>/` directory."""
    if slug.startswith("_") or not SLUG_RE.fullmatch(slug):
        print(f"ERROR: Invalid datapack slug '{slug}'.", file=sys.stderr)
        return 1

    dp_dir = DATAPACKS_DIR / slug
    if not dp_dir.exists():
        print(f"ERROR: No datapack harness found for '{slug}'.", file=sys.stderr)
        return 1

    if dry_run:
        print(f"[DRY-RUN] Would remove {dp_dir.relative_to(REPO_ROOT)}/")
    else:
        shutil.rmtree(dp_dir)
        print(f"Removed {dp_dir.relative_to(REPO_ROOT)}/")

    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Remove server/datapacks/<slug>/ directories."
    )
    parser.add_argument(
        "slugs",
        nargs="+",
        help="One or more datapack slugs under server/datapacks/<slug>/ to remove.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview removal without modifying files.",
    )
    args = parser.parse_args(argv)

    exit_code = 0
    for slug in args.slugs:
        rc = remove_single_datapack(slug, dry_run=args.dry_run)
        if rc != 0:
            exit_code = rc
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
