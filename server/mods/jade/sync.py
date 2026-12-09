#!/usr/bin/env python3
"""One-way deterministic configuration placement for Jade.

Places static configuration from `mods/jade/configs/` into `data/`:
- `server-plugin-overrides.json` -> `data/config/jade/server-plugin-overrides.json`
- `sort-order.json` -> `data/config/jade/sort-order.json`

Validates JSON schemas via Pydantic v2 (`JadeServerPluginOverrides`, `JadeSortOrder`),
client-only file exclusion, and secret guards before touching `data/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from jade.schema import (  # noqa: E402
    OVERRIDES_REL_PATH,
    SORT_ORDER_REL_PATH,
    JadeServerPluginOverrides,
    JadeSortOrder,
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
    OVERRIDES_REL_PATH: ("config", "jade", "server-plugin-overrides.json"),
    SORT_ORDER_REL_PATH: ("config", "jade", "sort-order.json"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "mods",
    "playerdata",
    "region",
    "entities",
    "poi",
    "jade.json",
    "disabled_plugins.json",
    "hide-blocks.json",
    "hide-entities.json",
    "hide-mob-effects.json",
    "profiles",
    "themes",
    "plugins",
    "cache",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/jade/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            OVERRIDES_REL_PATH: JadeServerPluginOverrides,
            SORT_ORDER_REL_PATH: JadeSortOrder,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Jade static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "jade",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Jade static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
