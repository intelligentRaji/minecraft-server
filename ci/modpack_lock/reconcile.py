"""Lockfile generation from modpack/ and modpack/ reconciliation from modpack.lock.json."""

from __future__ import annotations

import os
from pathlib import Path

from .schema import (
    ALL_CATEGORIES,
    LOCK_SCHEMA_VERSION,
    SAFE_JAR_NAME_RE,
    SERVER_CATEGORIES,
    LockedMod,
    ModpackLock,
    validate_lock_data,
)
from .sources import (
    compute_file_hashes,
    download_verified_jar,
    lookup_gdrive_folder_files,
    lookup_modrinth_by_sha512,
)


def _scan_modpack_jars(modpack_dir: Path) -> list[tuple[str, str, Path, str, str, int]]:
    """Collect regular non-symlink *.jar files with hashes across modpack_dir categories."""
    scanned: list[tuple[str, str, Path, str, str, int]] = []
    seen_server_names: dict[str, str] = {}

    for category in ALL_CATEGORIES:
        cat_dir = modpack_dir / category
        if not cat_dir.is_dir():
            continue
        if cat_dir.is_symlink():
            raise ValueError(f"Symlinked modpack category directory is forbidden: {cat_dir}")

        for entry in sorted(cat_dir.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                raise ValueError(f"Symlinked jar is forbidden in modpack/: {category}/{entry.name}")
            if not entry.is_file() or entry.suffix != ".jar":
                continue
            if not SAFE_JAR_NAME_RE.fullmatch(entry.name):
                raise ValueError(f"Unsafe jar filename in modpack/: {category}/{entry.name}")
            if category in SERVER_CATEGORIES:
                prior = seen_server_names.get(entry.name)
                if prior is not None:
                    raise ValueError(
                        f"Duplicate server jar filename '{entry.name}' across {prior} and {category}"
                    )
                seen_server_names[entry.name] = category

            sha256_hex, sha512_hex, size = compute_file_hashes(entry)
            scanned.append((category, entry.name, entry, sha256_hex, sha512_hex, size))
    return scanned


def generate_lockfile(
    modpack_dir: Path,
    *,
    existing_lock: ModpackLock | None = None,
    use_modrinth: bool = True,
    use_gdrive: bool = False,
    gdrive_binary: str = "gdrive",
) -> tuple[ModpackLock, list[str]]:
    """Generate a ModpackLock from modpack_dir, preserving valid unchanged entries and resolving sources."""
    if not modpack_dir.is_dir():
        raise FileNotFoundError(f"Modpack directory does not exist: {modpack_dir}")

    scanned = _scan_modpack_jars(modpack_dir)
    existing_by_key: dict[tuple[str, str], LockedMod] = {}
    if existing_lock is not None:
        existing_by_key = {(m.category, m.filename): m for m in existing_lock.mods}

    pending_indices: list[int] = []
    partial_entries: list[LockedMod | None] = []
    for category, filename, _, sha256_hex, _, size in scanned:
        prior = existing_by_key.get((category, filename))
        if prior is not None and prior.sha256 == sha256_hex and prior.size == size:
            partial_entries.append(prior)
        else:
            pending_indices.append(len(partial_entries))
            partial_entries.append(None)

    modrinth_matches: dict[str, dict[str, str]] = {}
    if use_modrinth and pending_indices:
        pending_sha512s = [scanned[idx][4] for idx in pending_indices]
        modrinth_matches = lookup_modrinth_by_sha512(pending_sha512s)

    still_missing = [
        idx for idx in pending_indices if scanned[idx][4] not in modrinth_matches
    ]
    gdrive_matches: dict[tuple[str, str], str] = {}
    if use_gdrive and still_missing:
        missing_categories = tuple(sorted({scanned[idx][0] for idx in still_missing}))
        gdrive_matches = lookup_gdrive_folder_files(missing_categories, gdrive_binary=gdrive_binary)

    unresolved: list[str] = []
    resolved_mods: list[LockedMod] = []
    for idx, item in enumerate(partial_entries):
        if item is not None:
            resolved_mods.append(item)
            continue

        category, filename, _, sha256_hex, sha512_hex, size = scanned[idx]
        mr = modrinth_matches.get(sha512_hex)
        if mr is not None:
            resolved_mods.append(
                LockedMod(
                    category=category,
                    filename=filename,
                    sha256=sha256_hex,
                    size=size,
                    source="modrinth",
                    url=mr["url"],
                    project_id=mr.get("project_id", ""),
                    version_id=mr.get("version_id", ""),
                )
            )
            continue

        file_id = gdrive_matches.get((category, filename))
        if file_id is not None:
            resolved_mods.append(
                LockedMod(
                    category=category,
                    filename=filename,
                    sha256=sha256_hex,
                    size=size,
                    source="gdrive",
                    file_id=file_id,
                )
            )
            continue

        unresolved.append(f"{category}/{filename}")

    lock = validate_lock_data(
        {
            "schema_version": LOCK_SCHEMA_VERSION,
            "mods": [m.to_dict() for m in resolved_mods],
        }
    )
    return lock, unresolved


def _collect_existing_category_jars(cat_dir: Path) -> dict[str, Path]:
    if not cat_dir.is_dir():
        return {}
    return {
        entry.name: entry
        for entry in sorted(cat_dir.iterdir(), key=lambda p: p.name)
        if entry.suffix == ".jar" and (entry.is_file() or entry.is_symlink())
    }


def sync_modpack_from_lock(
    lock: ModpackLock,
    modpack_dir: Path,
    *,
    categories: tuple[str, ...] = ALL_CATEGORIES,
    dry_run: bool = False,
    gdrive_binary: str = "gdrive",
) -> tuple[set[str], int, int, int]:
    """Reconcile modpack_dir/<category>/ against lock; return (changed_categories, updated, removed, unchanged)."""
    if not dry_run:
        modpack_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(modpack_dir, 0o755)

    changed_categories: set[str] = set()
    updated = 0
    removed = 0
    unchanged = 0

    for category in categories:
        cat_dir = modpack_dir / category
        if not dry_run:
            cat_dir.mkdir(parents=True, exist_ok=True)
            os.chmod(cat_dir, 0o755)

        desired = {mod.filename: mod for mod in lock.mods if mod.category == category}
        existing = _collect_existing_category_jars(cat_dir)

        for filename, dst_path in existing.items():
            if filename not in desired:
                changed_categories.add(category)
                removed += 1
                print(f"  [-] Removing stale mod ({category}): {filename}")
                if not dry_run:
                    dst_path.unlink()

        for filename, mod in sorted(desired.items()):
            dst_path = cat_dir / filename
            if (
                dst_path.exists()
                and not dst_path.is_symlink()
                and dst_path.is_file()
                and dst_path.stat().st_size == mod.size
                and compute_file_hashes(dst_path)[0] == mod.sha256
            ):
                unchanged += 1
                if not dry_run and (dst_path.stat().st_mode & 0o777) != 0o644:
                    os.chmod(dst_path, 0o644)
                continue

            changed_categories.add(category)
            updated += 1
            action = "Updating" if dst_path.exists() or dst_path.is_symlink() else "Downloading"
            print(f"  [+] {action} mod ({category}, {mod.source}): {filename}")
            if not dry_run:
                if dst_path.is_symlink():
                    dst_path.unlink()
                download_verified_jar(mod, dst_path, gdrive_binary=gdrive_binary)

    return changed_categories, updated, removed, unchanged
