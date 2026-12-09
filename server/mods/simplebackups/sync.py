#!/usr/bin/env python3
"""One-way deterministic configuration placement for Simple Backups.

Places static configurations from `mods/simplebackups/configs/` into `data/`:
- `simplebackups-common.toml` -> `data/config/simplebackups-common.toml`
- `simplebackups-server.toml` -> `data/world/serverconfig/simplebackups-server.toml`

Validates TOML schemas via Pydantic v2 (`SimpleBackupsCommonConfig`,
`SimpleBackupsServerConfig`), runtime state isolation, and secret guards before
touching `data/`. Never reads, copies, or modifies excluded backup archives or
runtime directories (`data/simplebackups/`, `data/logs/`, `data/world/` level/region data).
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from simplebackups.schema import (  # noqa: E402
    COMMON_REL_PATH,
    SERVER_REL_PATH,
    SimpleBackupsCommonConfig,
    SimpleBackupsServerConfig,
)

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
    COMMON_REL_PATH: ("config", "simplebackups-common.toml"),
    SERVER_REL_PATH: ("world", "serverconfig", "simplebackups-server.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "simplebackups",
    "logs",
    "world",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/simplebackups/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            COMMON_REL_PATH: SimpleBackupsCommonConfig,
            SERVER_REL_PATH: SimpleBackupsServerConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Simple Backups static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "simplebackups",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Simple Backups static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
