#!/usr/bin/env python3
"""One-way deterministic configuration placement for Just Enough Resources (JER).

Places static configuration from `mods/jeresources/configs/` into `data/`:
- `config/jeresources-common.toml` -> `data/config/jeresources-common.toml`
- `config/jeresources.toml` -> `data/config/jeresources.toml`

Validates TOML schema via Pydantic v2 (`JeResourcesConfig`), runtime state
isolation, and secret guards before touching `data/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from jeresources.schema import (  # noqa: E402
    COMMON_REL_PATH,
    MAIN_REL_PATH,
    JeResourcesConfig,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

REPO_ROOT = MOD_DIR.parent.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    COMMON_REL_PATH: ("config", "jeresources-common.toml"),
    MAIN_REL_PATH: ("config", "jeresources.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "world",
    "mods",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/jeresources/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            COMMON_REL_PATH: JeResourcesConfig,
            MAIN_REL_PATH: JeResourcesConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Just Enough Resources static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "jeresources",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Just Enough Resources static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
