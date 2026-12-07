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
    "limits": ("cooldownSeconds", "dailyRequestLimit", "blockConcurrentRequests"),
}

TIMEOUT_MS_RANGE: tuple[int, int] = (1000, 60000)
MIN_MESSAGE_LENGTH_RANGE: tuple[int, int] = (1, 200)
MAX_MESSAGE_LENGTH_RANGE: tuple[int, int] = (50, 2000)
COOLDOWN_SECONDS_RANGE: tuple[int, int] = (0, 3600)
DAILY_REQUEST_LIMIT_RANGE: tuple[int, int] = (0, 100)


def _with_rationale(errors: list[str], rationale: str) -> list[str]:
    return [f"{error} ({rationale})" for error in errors]


def _validate_int_range(
    table: dict[str, object],
    table_name: str,
    key: str,
    bounds: tuple[int, int],
    rationale: str,
) -> list[str]:
    if key not in table:
        return []
    value = table[key]
    low, high = bounds
    if is_strict_int(value) and low <= value <= high:
        return []
    return [
        f"{CONFIG_FILENAME} invariant violation: '{table_name}.{key}' must be an integer in "
        f"{low}..{high} (got {type(value).__name__}: {value!r}) {rationale}"
    ]


def _validate_bool(
    table: dict[str, object],
    table_name: str,
    key: str,
    rationale: str,
) -> list[str]:
    if key not in table:
        return []
    value = table[key]
    if isinstance(value, bool):
        return []
    return [
        f"{CONFIG_FILENAME} invariant violation: '{table_name}.{key}' must be a "
        f"boolean (got {type(value).__name__}: {value!r}) {rationale}"
    ]


def validate_mcissuereporter_common(data: object) -> list[str]:
    """Validate schema, types, range bounds, and cross-field invariants for `mcissuereporter-common.toml`."""
    errors = _with_rationale(
        check_table_keys(
            data,
            f"{CONFIG_FILENAME} [root]",
            tuple(EXPECTED_TABLES.keys()),
        ),
        "mcissuereporter-common.toml must declare only the [sidecar], [reporting], and [limits] ForgeConfigSpec "
        "tables; sidecar credentials and endpoints belong strictly in container environment variables, never in TOML",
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
        if isinstance(sidecar, dict):
            errors.extend(
                _validate_int_range(
                    sidecar,
                    "sidecar",
                    "timeoutMs",
                    TIMEOUT_MS_RANGE,
                    "to match SidecarConfig.MIN_TIMEOUT_MS..MAX_TIMEOUT_MS in mc-core so async HTTP calls to "
                    "mc-ai-sidecar neither fail prematurely under LLM latency nor hang indefinitely.",
                )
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
            errors.extend(
                _validate_bool(
                    reporting,
                    "reporting",
                    "includeCoordinates",
                    "because ForgeConfigSpec binds it as a strict true/false privacy toggle controlling whether "
                    "exact player block coordinates are attached to GitHub issues (default false for "
                    "public repositories).",
                )
            )
            errors.extend(
                _validate_int_range(
                    reporting,
                    "reporting",
                    "minMessageLength",
                    MIN_MESSAGE_LENGTH_RANGE,
                    "to match IssueReporterConfig's ForgeConfigSpec bounds so /issue rejects empty or "
                    "trivially short descriptions before calling mc-ai-sidecar.",
                )
            )
            errors.extend(
                _validate_int_range(
                    reporting,
                    "reporting",
                    "maxMessageLength",
                    MAX_MESSAGE_LENGTH_RANGE,
                    "to match IssueReporterConfig's ForgeConfigSpec bounds so /issue prevents oversized "
                    "chat payloads from reaching mc-ai-sidecar.",
                )
            )

            min_len = reporting.get("minMessageLength")
            max_len = reporting.get("maxMessageLength")
            if is_strict_int(min_len) and is_strict_int(max_len) and min_len > max_len:
                errors.append(
                    f"{CONFIG_FILENAME} invariant violation: 'reporting.minMessageLength' ({min_len}) must "
                    f"be <= 'reporting.maxMessageLength' ({max_len}) because IssueMessageValidator rejects "
                    "every /issue description when the minimum length exceeds the maximum length."
                )

    if "limits" in data:
        limits = data["limits"]
        errors.extend(
            _with_rationale(
                check_table_keys(
                    limits,
                    f"{CONFIG_FILENAME} [limits]",
                    EXPECTED_TABLES["limits"],
                ),
                "the [limits] table must match IssueReporterConfig's ForgeConfigSpec schema for mod-side "
                "per-player cooldown, daily cap, and concurrency protection",
            )
        )
        if isinstance(limits, dict):
            errors.extend(
                _validate_int_range(
                    limits,
                    "limits",
                    "cooldownSeconds",
                    COOLDOWN_SECONDS_RANGE,
                    "to match IssueReporterConfig's ForgeConfigSpec bounds.",
                )
            )
            errors.extend(
                _validate_int_range(
                    limits,
                    "limits",
                    "dailyRequestLimit",
                    DAILY_REQUEST_LIMIT_RANGE,
                    "to match IssueReporterConfig's ForgeConfigSpec bounds.",
                )
            )
            errors.extend(
                _validate_bool(
                    limits,
                    "limits",
                    "blockConcurrentRequests",
                    "because ForgeConfigSpec binds it as a strict true/false in-flight concurrency guard.",
                )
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
