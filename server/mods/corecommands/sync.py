#!/usr/bin/env python3
"""One-way deterministic configuration placement for CoreCommands.

Places static configuration from `mods/corecommands/configs/` into `data/`:
- `config.json` -> `data/config/corecommands/config.json`
- `rules.json` -> `data/config/corecommands/rules.json`

Validates JSON schemas via Pydantic v2 (`CoreCommandsConfig`, `CoreCommandsRules`),
runtime state isolation, and secret guards before touching `data/`.
Never reads, copies, or modifies excluded live player/world runtime state files in
`data/config/corecommands/` (`afkstatus.json`, `deathlocation.json`, `homes.json`,
`lastlocation.json`, `lastmessagerecipient.json`, `logoutposition.json`,
`playerjoinstatus.json`, `spawn.json`, `tparequests.json`, `warps.json`) or
runtime directories (`data/logs/`, `data/world/`).
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from corecommands.schema import (  # noqa: E402
    CONFIG_REL_PATH,
    RULES_REL_PATH,
    CoreCommandsConfig,
    CoreCommandsRules,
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
    CONFIG_REL_PATH: ("config", "corecommands", "config.json"),
    RULES_REL_PATH: ("config", "corecommands", "rules.json"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "afkstatus.json",
    "deathlocation.json",
    "homes.json",
    "lastlocation.json",
    "lastmessagerecipient.json",
    "logoutposition.json",
    "playerjoinstatus.json",
    "spawn.json",
    "tparequests.json",
    "warps.json",
    "logs",
    "world",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/corecommands/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            CONFIG_REL_PATH: CoreCommandsConfig,
            RULES_REL_PATH: CoreCommandsRules,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated CoreCommands static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "corecommands",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place CoreCommands static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
