#!/usr/bin/env python3
"""One-way deterministic configuration placement for Double Doors (Serilum).

Places static configuration from `mods/doubledoors/configs/` into `data/`:
- `config/serilum/doubledoors.json` -> `data/config/serilum/doubledoors.json`

Validates Serilum JSON schema via Pydantic v2 (`DoubleDoorsConfig`), sibling
Serilum isolation, runtime exclusions, and secret guards before touching `data/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from doubledoors.schema import (  # noqa: E402
    CONFIG_REL_PATH,
    DoubleDoorsConfig,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

SERVER_ROOT = MOD_DIR.parent.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(SERVER_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    CONFIG_REL_PATH: ("config", "serilum", "doubledoors.json"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "mods",
    "playerdata",
    "region",
    "entities",
    "poi",
    "world",
    "data",
    "collective.json",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/doubledoors/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {CONFIG_REL_PATH: DoubleDoorsConfig},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Double Doors static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "doubledoors",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Double Doors static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
