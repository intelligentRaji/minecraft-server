#!/usr/bin/env python3
"""One-way deterministic configuration placement for MC Issue Reporter.

Places static configuration from `mods/mcissuereporter/configs/` into `data/`:
- `mcissuereporter-common.toml` -> `data/config/mcissuereporter-common.toml`

Validates TOML schema via Pydantic v2 (`McIssueReporterCommonConfig`), runtime state
isolation, and secret guards before touching `data/`.
Sidecar endpoints and credentials (`AI_SIDECAR_URL`, `AI_SIDECAR_TOKEN`, `GITHUB_TOKEN`,
`GEMINI_API_KEY`) come strictly from container environment variables and are never stored in TOML.
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from mcissuereporter.schema import (  # noqa: E402
    CONFIG_FILENAME,
    McIssueReporterCommonConfig,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

SERVER_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(SERVER_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    CONFIG_FILENAME: ("config", CONFIG_FILENAME),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    ".env",
    ".env.local",
    ".env.prod",
    "secrets.toml",
    "secrets.json",
    "logs",
    "world",
    "mods",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES

EXTRA_SECRET_KEYS: frozenset[str] = frozenset({
    "token",
    "sidecartoken",
    "sidecar_token",
    "aisidecartoken",
    "ai_sidecar_token",
    "sidecarurl",
    "sidecar_url",
    "aisidecarurl",
    "ai_sidecar_url",
    "bearertoken",
    "bearer_token",
    "githubtoken",
    "github_token",
    "authtoken",
    "auth_token",
    "geminiapikey",
    "gemini_api_key",
})


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/mcissuereporter/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {CONFIG_FILENAME: McIssueReporterCommonConfig},
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
        extra_secret_keys=EXTRA_SECRET_KEYS,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated MC Issue Reporter static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "mcissuereporter",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place MC Issue Reporter static config into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
