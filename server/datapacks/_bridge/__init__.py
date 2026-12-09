"""Shared non-AI Pydantic v2 Datapack Bridge services for `datapacks/<slug>/sync.py`.

Organized by domain:
- `models`: Pydantic v2 manifest, pack.mcmeta, and ResourceLocation schemas
- `secrets`: secret pattern & credential key scanning
- `files`: Minecraft 1.20.1 path guards, SHA-256 hashing, atomic placement & pruning
- `validation`: pre-flight TOML/JSON Pydantic v2 validation & canonical JSON rendering
- `cli`: standard `--dry-run` / apply CLI runner
"""

from __future__ import annotations

from .cli import DatapackSyncModuleProtocol, run_datapack_sync_cli
from .files import (
    DEFAULT_FORBIDDEN_SUFFIXES,
    atomic_write_bytes,
    check_forbidden_entries,
    collect_pack_files,
    resolve_data_dir,
    resolve_world_datapacks_dir,
    sha256_bytes,
    sync_datapack_directory,
    validate_datapack_rel_path,
)
from .models import (
    MC_1_20_1_PACK_FORMAT,
    MOD_ID_RE,
    RESOURCE_LOCATION_RE,
    SLUG_RE,
    DatapackManifest,
    PackMcmeta,
    PackMetaSection,
    PackMode,
    ReloadScope,
    ResourceLocation,
    format_pydantic_error,
)
from .secrets import (
    SECRET_KEY_NAMES,
    SECRET_PATTERNS,
    scan_mapping_for_secrets,
    scan_text_for_secrets,
)
from .validation import (
    load_manifest,
    load_toml_config,
    render_canonical_json,
    validate_rendered_datapack,
    validate_static_datapack,
)

__all__ = [
    "DEFAULT_FORBIDDEN_SUFFIXES",
    "MC_1_20_1_PACK_FORMAT",
    "MOD_ID_RE",
    "RESOURCE_LOCATION_RE",
    "SECRET_KEY_NAMES",
    "SECRET_PATTERNS",
    "SLUG_RE",
    "DatapackManifest",
    "DatapackSyncModuleProtocol",
    "PackMcmeta",
    "PackMetaSection",
    "PackMode",
    "ReloadScope",
    "ResourceLocation",
    "atomic_write_bytes",
    "check_forbidden_entries",
    "collect_pack_files",
    "format_pydantic_error",
    "load_manifest",
    "load_toml_config",
    "render_canonical_json",
    "resolve_data_dir",
    "resolve_world_datapacks_dir",
    "run_datapack_sync_cli",
    "scan_mapping_for_secrets",
    "scan_text_for_secrets",
    "sha256_bytes",
    "sync_datapack_directory",
    "validate_datapack_rel_path",
    "validate_rendered_datapack",
    "validate_static_datapack",
]
