#!/usr/bin/env python3
"""One-way deterministic validation & placement for static `tf_larger_biomes` datapack.

Validates `manifest.toml` and raw Minecraft JSON files under `pack/` via Pydantic v2
(`PackMcmeta` and `RandomForestBiomesStack`), scans for secrets/forbidden entries, and
atomically places (with stale-file pruning) into `data/world/datapacks/tf_larger_biomes/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

DATAPACK_DIR = Path(__file__).resolve().parent
DATAPACKS_DIR = DATAPACK_DIR.parent
for _path in (str(DATAPACKS_DIR), str(DATAPACK_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from schema import TARGET_REL_PATH, RandomForestBiomesStack  # noqa: E402

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    resolve_data_dir,
    resolve_world_datapacks_dir,
    run_datapack_sync_cli,
    sync_datapack_directory,
    validate_static_datapack,
)

REPO_ROOT = DATAPACK_DIR.parent.parent
DATA_DIR = resolve_data_dir(REPO_ROOT)

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "world",
    "mods",
    "config",
    "datapacks",
})
FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_and_render() -> dict[str, bytes]:
    """Validate static `manifest.toml` and `pack/` files via Pydantic v2."""
    _, payload = validate_static_datapack(
        DATAPACK_DIR,
        json_validators={TARGET_REL_PATH: RandomForestBiomesStack},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )
    return payload


def apply_datapack(rendered_files: dict[str, bytes], dry_run: bool) -> tuple[int, int, int]:
    """Atomically sync validated files into `<DATA_DIR>/world/datapacks/tf_larger_biomes/`."""
    target_dir = resolve_world_datapacks_dir(DATA_DIR) / DATAPACK_DIR.name
    return sync_datapack_directory(target_dir, rendered_files, dry_run=dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_datapack_sync_cli(
        DATAPACK_DIR.name,
        validate_and_render,
        apply_datapack,
        argv=argv,
        description=(
            "Validate static Twilight Forest biome layer datapack JSON via Pydantic v2 "
            "and atomically sync into data/world/datapacks/tf_larger_biomes/."
        ),
    )


if __name__ == "__main__":
    sys.exit(main())
