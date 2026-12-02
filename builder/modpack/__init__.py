"""Declarative modpack.lock.json management and reconciliation."""

from __future__ import annotations

from .cli import main, parse_args
from .image_lock import load_lockfile_from_image
from .reconcile import generate_lockfile, stage_assets_from_dir, sync_modpack_from_lock
from .schema import (
    ALL_CATEGORIES,
    DEFAULT_LOCK_FILENAME,
    LOCK_SCHEMA_VERSION,
    SERVER_CATEGORIES,
    LockedMod,
    ModpackLock,
    diff_lock_categories,
    dump_lockfile,
    load_lockfile,
    parse_lock_bytes,
    validate_lock_data,
)

__all__ = [
    "ALL_CATEGORIES",
    "DEFAULT_LOCK_FILENAME",
    "LOCK_SCHEMA_VERSION",
    "SERVER_CATEGORIES",
    "LockedMod",
    "ModpackLock",
    "diff_lock_categories",
    "dump_lockfile",
    "generate_lockfile",
    "load_lockfile",
    "load_lockfile_from_image",
    "main",
    "parse_args",
    "parse_lock_bytes",
    "stage_assets_from_dir",
    "sync_modpack_from_lock",
    "validate_lock_data",
]
