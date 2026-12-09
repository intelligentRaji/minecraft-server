#!/usr/bin/env python3
"""One-way deterministic configuration placement for ModernFix.

Places static configuration from `mods/modernfix/configs/` into `data/`:
- `modernfix-common.toml` -> `data/config/modernfix-common.toml`
- `modernfix-mixins.properties` -> `data/config/modernfix-mixins.properties`

Validates schemas via Pydantic v2 (`ModernFixCommonConfig`, `ModernFixMixinsProperties`),
runtime state isolation, and secret guards before touching `data/`.
Never reads, copies, or modifies excluded runtime directories (`data/logs/`, `data/world/`,
`data/mods/`).
"""

from __future__ import annotations

import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from modernfix.schema import (  # noqa: E402
    COMMON_REL_PATH,
    MIXINS_REL_PATH,
    ModernFixCommonConfig,
    ModernFixMixinsProperties,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    scan_mapping_for_secrets,
    validate_pydantic_model,
    validate_static_configs,
)

REPO_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    COMMON_REL_PATH: ("config", "modernfix-common.toml"),
    MIXINS_REL_PATH: ("config", "modernfix-mixins.properties"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "world",
    "mods",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def validate_modernfix_mixins(raw_text: str, rel: str) -> list[str]:
    """Validate syntax, Pydantic schema, and secret guards for `modernfix-mixins.properties`."""
    errors: list[str] = []
    parsed_props: dict[str, str] = {}

    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith(("#", "!")):
            continue

        if "=" not in raw_line:
            errors.append(
                f"{rel}:{line_no} invariant violation: non-comment line must be a 'key=value' "
                f"assignment (got {raw_line!r}) so ModernFix's Java Properties parser can load it cleanly."
            )
            continue

        raw_key, raw_val = raw_line.split("=", 1)
        key = raw_key.strip()
        value = raw_val.strip()

        if not key:
            errors.append(
                f"{rel}:{line_no} invariant violation: property key must be non-empty "
                "(blank keys are invalid in ModernFix's mixin override properties)."
            )
            continue

        parsed_props[key] = value

    errors.extend(validate_pydantic_model(parsed_props, ModernFixMixinsProperties, rel))
    errors.extend(scan_mapping_for_secrets(parsed_props, rel))
    return errors


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/modernfix/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            COMMON_REL_PATH: ModernFixCommonConfig,
            MIXINS_REL_PATH: lambda raw: validate_modernfix_mixins(
                raw, MIXINS_REL_PATH
            ),
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated ModernFix static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "modernfix",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place ModernFix static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
