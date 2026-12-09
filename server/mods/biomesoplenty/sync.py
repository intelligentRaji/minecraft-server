#!/usr/bin/env python3
"""One-way deterministic configuration placement for Biomes O' Plenty.

Places static configuration from `mods/biomesoplenty/configs/` into `data/`:
- `config/biomesoplenty/biome_toggles.json` -> `data/config/biomesoplenty/biome_toggles.json`
- `config/biomesoplenty/gameplay.toml` -> `data/config/biomesoplenty/gameplay.toml`
- `config/biomesoplenty/generation.toml` -> `data/config/biomesoplenty/generation.toml`

Validates schemas via Pydantic v2 (`BiomeTogglesConfig`, `GameplayConfig`,
`GenerationConfig`), runtime state isolation, and secret guards before touching `data/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from biomesoplenty.schema import (  # noqa: E402
    BIOME_TOGGLES_REL_PATH,
    GAMEPLAY_REL_PATH,
    GENERATION_REL_PATH,
    BiomeTogglesConfig,
    GameplayConfig,
    GenerationConfig,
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
    BIOME_TOGGLES_REL_PATH: ("config", "biomesoplenty", "biome_toggles.json"),
    GAMEPLAY_REL_PATH: ("config", "biomesoplenty", "gameplay.toml"),
    GENERATION_REL_PATH: ("config", "biomesoplenty", "generation.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "world",
    "mods",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/biomesoplenty/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            BIOME_TOGGLES_REL_PATH: BiomeTogglesConfig,
            GAMEPLAY_REL_PATH: GameplayConfig,
            GENERATION_REL_PATH: GenerationConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated Biomes O' Plenty static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "biomesoplenty",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place Biomes O' Plenty static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
