"""Global server datapack synchronization package (`python3 -m sync_datapacks`)."""

from __future__ import annotations

from .cli import main, parse_args
from .discovery import (
    discover_delivered_mod_ids,
    discover_sync_scripts,
    filter_scripts_by_required_mods,
)
from .paths import REPO_ROOT, resolve_data_dir, resolve_datapacks_dir, resolve_state_file
from .state import (
    ManagedDatapacksState,
    load_managed_slugs,
    prune_removed_datapacks,
    save_managed_slugs,
)

__all__ = [
    "REPO_ROOT",
    "ManagedDatapacksState",
    "discover_delivered_mod_ids",
    "discover_sync_scripts",
    "filter_scripts_by_required_mods",
    "load_managed_slugs",
    "main",
    "parse_args",
    "prune_removed_datapacks",
    "resolve_data_dir",
    "resolve_datapacks_dir",
    "resolve_state_file",
    "save_managed_slugs",
]
