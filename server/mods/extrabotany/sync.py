#!/usr/bin/env python3
"""One-way deterministic configuration placement for ExtraBotany.

Places static configuration from `mods/extrabotany/configs/` into `data/`:
- `config/extrabotany-common.toml` -> `data/config/extrabotany-common.toml`

Validates TOML schema via Pydantic v2 (`ExtraBotanyCommonConfig`), runtime
state isolation, and secret guards before touching `data/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from extrabotany.schema import (  # noqa: E402
    TARGET_REL_PATH,
    ExtraBotanyCommonConfig,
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
    TARGET_REL_PATH: ("config", "extrabotany-common.toml"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "world",
    "mods",
    "extrabotany-client.toml",
    "extrabotany-server.toml",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/extrabotany/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {TARGET_REL_PATH: ExtraBotanyCommonConfig},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated ExtraBotany static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "extrabotany",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place ExtraBotany static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
