"""CLI argument parsing and entry point for server datapack synchronization."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from datapacks._bridge.files import resolve_world_datapacks_dir

from . import discovery, paths, state


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Validate and synchronize tracked server datapacks from "
            "server/datapacks/<slug>/ into data/world/datapacks/<slug>/."
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview datapack placement/pruning without modifying data/.",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Minecraft runtime data directory containing mods/ and world/.",
    )
    parser.add_argument(
        "--datapack",
        dest="datapack_slug",
        metavar="SLUG",
        help="Only run datapacks/<SLUG>/sync.py (when its required_mods are delivered).",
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
    datapacks_dir: Path | None = None,
    server_root: Path | None = None,
) -> int:
    """Discover, filter against delivered mods, execute sync scripts, and prune removed packs."""
    args = parse_args(argv)
    resolved_root = paths.REPO_ROOT if server_root is None else server_root

    try:
        all_scripts = discovery.discover_sync_scripts(
            args.datapack_slug,
            datapacks_dir=datapacks_dir,
            server_root=resolved_root,
        )
    except FileNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    data_dir = paths.resolve_data_dir(resolved_root, args.data_dir)
    data_mods_dir = data_dir / "mods"
    world_datapacks_dir = resolve_world_datapacks_dir(data_dir)
    state_file = paths.resolve_state_file(data_dir)

    try:
        previously_managed = state.load_managed_slugs(state_file)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    delivered_mod_ids = discovery.discover_delivered_mod_ids(data_mods_dir)

    try:
        selected, omitted = discovery.filter_scripts_by_required_mods(
            all_scripts, delivered_mod_ids
        )
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if omitted:
        details = ", ".join(
            f"{slug} (missing: {', '.join(missing)})" for slug, missing in omitted
        )
        print(
            "Omitting datapack(s) whose required mod(s) are not delivered in "
            f"{data_mods_dir}: {details}"
        )

    mode_label = "DRY-RUN" if args.dry_run else "SYNC"
    if not selected and not previously_managed:
        print("No datapacks to synchronize.")
        return 0

    print(f"=== [{mode_label}] Running {len(selected)} datapack sync script(s) ===")

    child_env = os.environ.copy()
    child_env["MC_DATA_DIR"] = str(data_dir)

    active_slugs: set[str] = set()
    for script, manifest in selected:
        slug = manifest.slug
        cmd = [sys.executable, str(script)]
        if args.dry_run:
            cmd.append("--dry-run")

        result = subprocess.run(cmd, cwd=resolved_root, env=child_env)
        if result.returncode != 0:
            display_path = _display_script_path(script, resolved_root)
            print(
                f"ERROR: Datapack sync failed for '{slug}' "
                f"({display_path}, exit code {result.returncode}).",
                file=sys.stderr,
            )
            return result.returncode
        active_slugs.add(slug)

    if args.datapack_slug is None:
        try:
            state.prune_removed_datapacks(
                world_datapacks_dir,
                previously_managed,
                active_slugs,
                dry_run=args.dry_run,
            )
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        next_managed = active_slugs
    else:
        next_managed = previously_managed | active_slugs

    if next_managed or state_file.exists():
        state.save_managed_slugs(state_file, next_managed, dry_run=args.dry_run)

    print(f"=== [{mode_label}] All {len(selected)} datapack(s) synchronized cleanly ===")
    return 0
