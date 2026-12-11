"""Standard CLI runner for `server/datapacks/<slug>/sync.py` scripts."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Protocol


class DatapackSyncModuleProtocol(Protocol):
    """Typed interface for dynamically imported `datapacks/<slug>/sync.py` modules."""

    DATAPACK_DIR: Path
    DATA_DIR: Path

    def validate_and_render(self) -> dict[str, bytes]: ...

    def apply_datapack(
        self, rendered_files: dict[str, bytes], dry_run: bool
    ) -> tuple[int, int, int]: ...

    def main(self, argv: list[str] | None = None) -> int: ...


def run_datapack_sync_cli[T](
    slug: str,
    validate_fn: Callable[[], T],
    apply_fn: Callable[[T, bool], tuple[int, int, int]],
    argv: list[str] | None = None,
    description: str | None = None,
) -> int:
    """Standard CLI runner for `server/datapacks/<slug>/sync.py` scripts."""
    parser = argparse.ArgumentParser(
        description=description
        or f"Validate and synchronize datapack '{slug}' into data/world/datapacks/{slug}/."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and preview changes without modifying files in data/.",
    )
    args = parser.parse_args(argv)

    try:
        validated = validate_fn()
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"[{slug}/sync.py] ERROR: {exc}", file=sys.stderr)
        return 1

    changed, unchanged, pruned = apply_fn(validated, args.dry_run)
    total = changed + unchanged
    mode = "DRY-RUN" if args.dry_run else "APPLIED"
    print(
        f"[{slug}/sync.py] {mode}: {changed} changed, {unchanged} unchanged, "
        f"{pruned} pruned (total {total} files verified)."
    )
    return 0
