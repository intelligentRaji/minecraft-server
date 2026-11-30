"""Mod configuration synchronization package."""

from __future__ import annotations

from .cli import main, parse_args
from .discovery import (
    discover_delivered_mod_ids,
    discover_sync_scripts,
    extract_mod_ids_from_jar,
    filter_scripts_for_delivered_mods,
)
from .paths import REPO_ROOT, resolve_data_dir, resolve_mods_dir

__all__ = [
    "REPO_ROOT",
    "discover_delivered_mod_ids",
    "discover_sync_scripts",
    "extract_mod_ids_from_jar",
    "filter_scripts_for_delivered_mods",
    "main",
    "parse_args",
    "resolve_data_dir",
    "resolve_mods_dir",
]
