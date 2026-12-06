#!/usr/bin/env python3
"""One-way deterministic configuration placement for MC Issue Reporter.

Places static configuration from `mods/mcissuereporter/configs/` into `data/`:
- `mcissuereporter-common.toml` -> `data/config/mcissuereporter-common.toml`

Validates TOML schema, value types, range and cross-field invariants, runtime state isolation,
and secret guards before touching `data/`.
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

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    check_table_keys,
    is_strict_int,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

SERVER_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(SERVER_ROOT)

CONFIG_FILENAME = "mcissuereporter-common.toml"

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

EXPECTED_TABLES: dict[str, tuple[str, ...]] = {
    "sidecar": ("timeoutMs",),
    "reporting": ("includeCoordinates", "minMessageLength", "maxMessageLength"),
}

TIMEOUT_MS_RANGE: tuple[int, int] = (1000, 60000)
MIN_MESSAGE_LENGTH_RANGE: tuple[int, int] = (1, 200)
MAX_MESSAGE_LENGTH_RANGE: tuple[int, int] = (50, 2000)


def _with_rationale(errors: list[str], rationale: str) -> list[str]:
    return [f"{error} ({rationale})" for error in errors]


def validate_mcissuereporter_common(data: object) -> list[str]:
    """Validate schema, types, range bounds, and cross-field invariants for `mcissuereporter-common.toml`."""
    errors = _with_rationale(
        check_table_keys(
            data,
            f"{CONFIG_FILENAME} [root]",
            tuple(EXPECTED_TABLES.keys()),
        ),
        "mcissuereporter-common.toml must declare only the [sidecar] and [reporting] ForgeConfigSpec tables; "
        "sidecar credentials and endpoints belong strictly in container environment variables, never in TOML",
    )
    if not isinstance(data, dict):
        return errors

    if "sidecar" in data:
        sidecar = data["sidecar"]
        errors.extend(
            _with_rationale(
                check_table_keys(
                    sidecar,
                    f"{CONFIG_FILENAME} [sidecar]",
                    EXPECTED_TABLES["sidecar"],
                ),
                "only HTTP timeoutMs is configured in TOML; AI_SIDECAR_URL and AI_SIDECAR_TOKEN must come "
                "strictly from container environment variables",
            )
        )
        if isinstance(sidecar, dict) and "timeoutMs" in sidecar:
            timeout_ms = sidecar["timeoutMs"]
            low, high = TIMEOUT_MS_RANGE
            if not is_strict_int(timeout_ms) or not (low <= timeout_ms <= high):
                errors.append(
                    f"{CONFIG_FILENAME} invariant violation: 'sidecar.timeoutMs' must be an integer in "
                    f"{low}..{high} (got {type(timeout_ms).__name__}: {timeout_ms!r}) to match "
                    "SidecarConfig.MIN_TIMEOUT_MS..MAX_TIMEOUT_MS in mc-core so async HTTP calls to "
                    "mc-ai-sidecar neither fail prematurely under LLM latency nor hang indefinitely."
                )

    if "reporting" in data:
        reporting = data["reporting"]
        errors.extend(
            _with_rationale(
                check_table_keys(
                    reporting,
                    f"{CONFIG_FILENAME} [reporting]",
                    EXPECTED_TABLES["reporting"],
                ),
                "the [reporting] table must match IssueReporterConfig's ForgeConfigSpec schema with no "
                "unvalidated, runtime, or secret keys",
            )
        )
        if isinstance(reporting, dict):
            if "includeCoordinates" in reporting:
                include_coords = reporting["includeCoordinates"]
                if not isinstance(include_coords, bool):
                    errors.append(
                        f"{CONFIG_FILENAME} invariant violation: 'reporting.includeCoordinates' must be a "
                        f"boolean (got {type(include_coords).__name__}: {include_coords!r}) because "
                        "ForgeConfigSpec binds it as a strict true/false privacy toggle controlling whether "
                        "exact player block coordinates are attached to GitHub issues (default false for "
                        "public repositories)."
                    )

            min_len = reporting.get("minMessageLength")
            if "minMessageLength" in reporting:
                min_low, min_high = MIN_MESSAGE_LENGTH_RANGE
                if not is_strict_int(min_len) or not (min_low <= min_len <= min_high):
                    errors.append(
                        f"{CONFIG_FILENAME} invariant violation: 'reporting.minMessageLength' must be an "
                        f"integer in {min_low}..{min_high} (got {type(min_len).__name__}: {min_len!r}) to "
                        "match IssueReporterConfig's ForgeConfigSpec bounds so /issue rejects empty or "
                        "trivially short descriptions before calling mc-ai-sidecar."
                    )

            max_len = reporting.get("maxMessageLength")
            if "maxMessageLength" in reporting:
                max_low, max_high = MAX_MESSAGE_LENGTH_RANGE
                if not is_strict_int(max_len) or not (max_low <= max_len <= max_high):
                    errors.append(
                        f"{CONFIG_FILENAME} invariant violation: 'reporting.maxMessageLength' must be an "
                        f"integer in {max_low}..{max_high} (got {type(max_len).__name__}: {max_len!r}) to "
                        "match IssueReporterConfig's ForgeConfigSpec bounds so /issue prevents oversized "
                        "chat payloads from reaching mc-ai-sidecar."
                    )

            if is_strict_int(min_len) and is_strict_int(max_len) and min_len > max_len:
                errors.append(
                    f"{CONFIG_FILENAME} invariant violation: 'reporting.minMessageLength' ({min_len}) must "
                    f"be <= 'reporting.maxMessageLength' ({max_len}) because IssueMessageValidator rejects "
                    "every /issue description when the minimum length exceeds the maximum length."
                )

    return errors


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/mcissuereporter/configs/` before placement."""
    return validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {CONFIG_FILENAME: validate_mcissuereporter_common},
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
