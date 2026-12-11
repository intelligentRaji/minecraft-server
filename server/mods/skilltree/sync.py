#!/usr/bin/env python3
"""One-way deterministic configuration placement for Passive Skill Tree.

Places static configurations from `mods/skilltree/configs/` into `data/`:
- `skilltree-common.toml` -> `data/config/skilltree-common.toml`
- `skilltree-server.toml` -> `data/world/serverconfig/skilltree-server.toml`

Validates TOML schemas via Pydantic v2 (`SkillTreeCommonConfig`, `SkillTreeServerConfig`),
runtime state isolation, and secret guards before touching `data/`.
Never reads, copies, or modifies excluded world/player runtime directories (`data/world/playerdata/`,
`data/world/` level/region data, `data/logs/`, `data/mods/`).
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from skilltree.schema import (  # noqa: E402
    EQUIPMENT_SOCKET_KEYS,
    SkillTreeCommonConfig,
    SkillTreeServerConfig,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

__all__ = [
    "CONFIGS_DIR",
    "DATA_DIR",
    "EQUIPMENT_SOCKET_KEYS",
    "FORBIDDEN_NAMES",
    "FORBIDDEN_SUFFIXES",
    "STATIC_FILES",
    "apply_configs",
    "main",
    "validate_configs",
]

REPO_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    "skilltree-common.toml": ("config", "skilltree-common.toml"),
    "skilltree-server.toml": ("world", "serverconfig", "skilltree-server.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "world",
    "playerdata",
    "logs",
    "mods",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/skilltree/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            "skilltree-common.toml": SkillTreeCommonConfig,
            "skilltree-server.toml": SkillTreeServerConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Passive Skill Tree static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "skilltree",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Passive Skill Tree static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
