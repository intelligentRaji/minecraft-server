#!/usr/bin/env python3
"""One-way deterministic configuration placement for Curios.

Places static configuration from `mods/curios/configs/` into `data/`:
- `config/curios-common.toml` -> `data/config/curios-common.toml`
- `world/serverconfig/curios-server.toml` -> `data/world/serverconfig/curios-server.toml`

Validates TOML schemas via Pydantic v2 (`CuriosCommonConfig`, `CuriosServerConfig`),
runtime state isolation, and secret guards before touching `data/`.
Per-player curio inventories and runtime tags live in `data/world/playerdata/`
and are never touched by this bridge.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from curios.schema import (  # noqa: E402
    COMMON_REL_PATH,
    SERVER_REL_PATH,
    CuriosCommonConfig,
    CuriosServerConfig,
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
    COMMON_REL_PATH: ("config", "curios-common.toml"),
    SERVER_REL_PATH: ("world", "serverconfig", "curios-server.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "mods",
    "playerdata",
    "region",
    "entities",
    "poi",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/curios/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            COMMON_REL_PATH: CuriosCommonConfig,
            SERVER_REL_PATH: CuriosServerConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Curios static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "curios",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Curios static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
