"""Reconciliation of data/mods/ against mods delivered by modsync-api."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from pathlib import Path

from . import api_client, fs


def reconcile_mods(
    desired_names: Iterable[str],
    data_mods_dir: Path | None,
    *,
    dry_run: bool,
    sync_entry: Callable[[str, Path, int | None, int | None], bool],
) -> tuple[int, int, int]:
    """Reconcile data_mods_dir against desired_names, returning (updated, removed, unchanged)."""
    resolved_data_mods = fs.resolve_data_mods_dir() if data_mods_dir is None else data_mods_dir
    desired_set = set(desired_names)
    existing = fs.collect_jars(resolved_data_mods)
    target_uid, target_gid = fs.resolve_target_ownership(resolved_data_mods)

    if not dry_run:
        created = not resolved_data_mods.exists()
        resolved_data_mods.mkdir(parents=True, exist_ok=True)
        if created and os.geteuid() == 0 and target_uid is not None and target_gid is not None:
            os.chown(resolved_data_mods, target_uid, target_gid)

    removed = 0
    for name, path in existing.items():
        if name not in desired_set:
            print(f"  [-] Removing stale mod: {name}")
            removed += 1
            if not dry_run:
                path.unlink()

    updated = 0
    unchanged = 0
    for name in sorted(desired_set):
        dst_path = resolved_data_mods / name
        was_existing = dst_path.exists()
        if sync_entry(name, dst_path, target_uid, target_gid):
            action = "Updating" if was_existing else "Adding"
            print(f"  [+] {action} mod: {name}")
            updated += 1
        else:
            unchanged += 1

    return updated, removed, unchanged


def sync_server_mods(
    base_url: str,
    admin_token: str,
    data_mods_dir: Path | None = None,
    *,
    dry_run: bool = False,
) -> tuple[int, int, int]:
    """Synchronize server-client and server-only jars into data/mods/ from modsync-api."""
    desired = api_client.fetch_server_manifest(base_url, admin_token)

    def _sync_remote(name: str, dst_path: Path, uid: int | None, gid: int | None) -> bool:
        download_url, expected_sha256, expected_size = desired[name]
        needs_download = (
            not dst_path.exists()
            or dst_path.stat().st_size != expected_size
            or fs.sha256_file(dst_path) != expected_sha256
        )
        if needs_download and not dry_run:
            api_client.atomic_download_jar(
                download_url,
                admin_token,
                dst_path,
                expected_sha256,
                expected_size,
                uid,
                gid,
            )
        return needs_download

    return reconcile_mods(desired.keys(), data_mods_dir, dry_run=dry_run, sync_entry=_sync_remote)
