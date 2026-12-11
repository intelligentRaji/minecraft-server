#!/usr/bin/env python3
"""One-way deterministic configuration placement for Collective (Serilum).

Places static configuration from `mods/collective/configs/` into `data/`:
- `config/serilum/collective.json` -> `data/config/serilum/collective.json`

Shared-directory and runtime isolation invariants:
- `data/config/serilum/` is shared with sibling Serilum mods (e.g. `doubledoors.json`);
  this script manages only `config/serilum/collective.json` and never touches siblings.
- Never reads, copies, or modifies runtime caches (`data/serilum/`) or live world state
  (`world/data/collective/itemnametranslation.txt`).
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from collective.schema import REL_PATH, CollectiveConfig  # noqa: E402

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

SERVER_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(SERVER_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    REL_PATH: ("config", "serilum", "collective.json"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "doubledoors.json",
    "itemnametranslation.txt",
    "cache",
    "data",
    "world",
    "logs",
    "mods",
    "playerdata",
    "region",
    "entities",
    "poi",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = (*DEFAULT_FORBIDDEN_SUFFIXES, ".dat", ".txt")


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/collective/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {REL_PATH: CollectiveConfig},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Collective static config into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for synchronizing Collective static configuration."""
    return run_sync_cli(
        "collective",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Collective static config into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
