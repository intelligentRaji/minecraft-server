"""CLI argument parsing and entry point for mod configuration synchronization."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import discovery, paths


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Synchronize tracked mod configurations from mods/<slug>/configs/ into data/."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview configuration placement without modifying files in data/.",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Minecraft runtime data directory containing mods/ and config/.",
    )
    parser.add_argument(
        "--mod",
        dest="mod_slug",
        metavar="SLUG",
        help="Only run mods/<SLUG>/sync.py for the specified mod (when present in data/mods/).",
    )
    return parser.parse_args(argv)


def _display_script_path(script: Path, server_root: Path) -> Path:
    try:
        return script.relative_to(server_root)
    except ValueError:
        return script


def main(
    argv: list[str] | None = None,
    *,
    mods_dir: Path | None = None,
    server_root: Path | None = None,
) -> int:
    """Discover, filter against delivered mods, and execute per-mod sync scripts."""
    args = parse_args(argv)
    resolved_root = paths.REPO_ROOT if server_root is None else server_root

    try:
        all_scripts = discovery.discover_sync_scripts(
            args.mod_slug,
            mods_dir=mods_dir,
            server_root=resolved_root,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if not all_scripts:
        print("No mods/*/sync.py scripts found.")
        return 0

    data_dir = paths.resolve_data_dir(resolved_root, args.data_dir)
    data_mods_dir = data_dir / "mods"
    delivered_mod_ids = discovery.discover_delivered_mod_ids(data_mods_dir)
    scripts, omitted = discovery.filter_scripts_for_delivered_mods(all_scripts, delivered_mod_ids)

    if omitted:
        print(
            "Omitting configuration(s) for mod(s) not delivered in "
            f"{data_mods_dir}: {', '.join(omitted)}"
        )

    if not scripts:
        print(f"No mod configurations matched delivered mods in {data_mods_dir}.")
        return 0

    mode_label = "DRY-RUN" if args.dry_run else "SYNC"
    print(f"=== [{mode_label}] Running {len(scripts)} mod configuration sync script(s) ===")

    child_env = os.environ.copy()
    child_env["MC_DATA_DIR"] = str(data_dir)

    for script in scripts:
        slug = script.parent.name
        cmd = [sys.executable, str(script)]
        if args.dry_run:
            cmd.append("--dry-run")

        result = subprocess.run(cmd, cwd=resolved_root, env=child_env)
        if result.returncode != 0:
            display_path = _display_script_path(script, resolved_root)
            print(
                f"ERROR: Configuration sync failed for mod '{slug}' "
                f"({display_path}, exit code {result.returncode}).",
                file=sys.stderr,
            )
            return result.returncode

    print(f"=== [{mode_label}] All {len(scripts)} mod configuration(s) synchronized cleanly ===")
    return 0
