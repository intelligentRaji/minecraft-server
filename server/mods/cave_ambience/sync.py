#!/usr/bin/env python3
"""One-way deterministic configuration placement for Cave Ambience.

Places `mods/cave_ambience/configs/serverconfig/cave_ambience-server.toml` into
`data/world/serverconfig/` after Pydantic v2 validation and secret guards.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from cave_ambience.schema import TARGET_REL_PATH, CaveAmbienceServerConfig  # noqa: E402

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

REPO_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    TARGET_REL_PATH: ("world", "serverconfig", "cave_dweller-server.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({"logs", "world", "mods"})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate the static config in `mods/cave_ambience/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {TARGET_REL_PATH: CaveAmbienceServerConfig},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place the validated Cave Ambience config into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "cave_ambience",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place the Cave Ambience server config into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
