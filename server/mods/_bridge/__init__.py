"""Shared non-AI Mod Bridge services for `mods/<slug>/sync.py` scripts.

Organized by domain:
- `secrets`: secret pattern & credential key scanning
- `schema`: Pydantic v2 base model, shared types, pinned custom values, and error formatting
- `files`: forbidden entry guards, SHA-256 hashing, and atomic file placement
- `validation`: pre-flight static config directory validation pipeline
- `cli`: standard `--dry-run` / apply CLI runner
"""

from __future__ import annotations

from .cli import SyncModuleProtocol, TargetDirSyncModuleProtocol, run_sync_cli
from .files import (
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    atomic_write_bytes,
    check_forbidden_entries,
    collect_config_files,
    resolve_data_dir,
    sha256_bytes,
    sync_static_file,
)
from .schema import (
    RESOURCE_LOCATION_RE,
    FiniteNumber,
    NonEmptyStr,
    ResourceLocation,
    StrictModConfigModel,
    custom_value,
    format_pydantic_error,
    validate_pydantic_model,
)
from .secrets import (
    SECRET_KEY_NAMES,
    SECRET_PATTERNS,
    scan_mapping_for_secrets,
    scan_text_for_secrets,
)
from .validation import ConfigValidator, validate_static_configs

__all__ = [
    "DEFAULT_FORBIDDEN_SUFFIXES",
    "RESOURCE_LOCATION_RE",
    "SECRET_KEY_NAMES",
    "SECRET_PATTERNS",
    "ConfigValidator",
    "FiniteNumber",
    "NonEmptyStr",
    "ResourceLocation",
    "StrictModConfigModel",
    "SyncModuleProtocol",
    "TargetDirSyncModuleProtocol",
    "apply_static_files",
    "atomic_write_bytes",
    "check_forbidden_entries",
    "collect_config_files",
    "custom_value",
    "format_pydantic_error",
    "resolve_data_dir",
    "run_sync_cli",
    "scan_mapping_for_secrets",
    "scan_text_for_secrets",
    "sha256_bytes",
    "sync_static_file",
    "validate_pydantic_model",
    "validate_static_configs",
]
