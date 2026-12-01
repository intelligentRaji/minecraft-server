"""Lockfile generation from local assets/ and verified reconciliation into modpack/."""

from __future__ import annotations

import os
from dataclasses import dataclass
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
from .sources import atomic_copy_verified_jar, compute_file_sha256_and_size, verify_source_jar


@dataclass(frozen=True)
class _DesiredJar:
    src_path: Path
    sha256: str
    size: int
    verify_before_copy: bool = False


def _collect_category_jars(cat_dir: Path) -> dict[str, Path]:
    if not cat_dir.is_dir():
        return {}
    return {
        entry.name: entry
        for entry in sorted(cat_dir.iterdir(), key=lambda p: p.name)
        if entry.suffix == ".jar" and (entry.is_file() or entry.is_symlink())
    }


def _scan_modpack_jars(modpack_dir: Path) -> list[tuple[str, str, Path, str, int]]:
    """Collect regular non-symlink *.jar files with sha256 and byte sizes across categories."""
    scanned: list[tuple[str, str, Path, str, int]] = []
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

            sha256_hex, size = compute_file_sha256_and_size(entry)
            scanned.append((category, entry.name, entry, sha256_hex, size))
    return scanned


def _reconcile_category(
    category: str,
    dest_dir: Path,
    desired: dict[str, _DesiredJar],
    *,
    kind_label: str,
    copy_verb: str,
    dry_run: bool,
) -> tuple[bool, int, int, int]:
    """Reconcile one category directory against desired jars; return (changed, updated, removed, unchanged)."""
    if not dry_run:
        dest_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(dest_dir, 0o755)

    changed = False
    updated = 0
    removed = 0
    unchanged = 0
    existing = _collect_category_jars(dest_dir)

    for filename, dst_path in existing.items():
        if filename not in desired:
            changed = True
            removed += 1
            print(f"  [-] Removing stale {kind_label} ({category}): {filename}")
            if not dry_run:
                dst_path.unlink()

    for filename, spec in sorted(desired.items()):
        dst_path = dest_dir / filename
        if (
            dst_path.exists()
            and not dst_path.is_symlink()
            and dst_path.is_file()
            and dst_path.stat().st_size == spec.size
            and compute_file_sha256_and_size(dst_path)[0] == spec.sha256
        ):
            unchanged += 1
            if not dry_run and (dst_path.stat().st_mode & 0o777) != 0o644:
                os.chmod(dst_path, 0o644)
            continue

        if spec.verify_before_copy:
            verify_source_jar(spec.src_path, expected_sha256=spec.sha256, expected_size=spec.size)

        changed = True
        updated += 1
        action = "Updating" if dst_path.exists() or dst_path.is_symlink() else copy_verb
        print(f"  [+] {action} {kind_label} ({category}): {filename}")
        if not dry_run:
            if dst_path.is_symlink():
                dst_path.unlink()
            atomic_copy_verified_jar(
                spec.src_path,
                dst_path,
                expected_sha256=spec.sha256,
                expected_size=spec.size,
            )

    return changed, updated, removed, unchanged


def stage_assets_from_dir(
    source_dir: Path,
    assets_dir: Path,
    *,
    dry_run: bool = False,
) -> tuple[int, int, int]:
    """Mirror regular jars from source_dir into assets_dir; return (updated, removed, unchanged)."""
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Source modpack directory does not exist: {source_dir}")

    desired_by_cat: dict[str, dict[str, _DesiredJar]] = {cat: {} for cat in ALL_CATEGORIES}
    for category, filename, src_path, sha256_hex, size in _scan_modpack_jars(source_dir):
        desired_by_cat[category][filename] = _DesiredJar(src_path=src_path, sha256=sha256_hex, size=size)

    if not dry_run:
        assets_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(assets_dir, 0o755)

    updated = removed = unchanged = 0
    for category in ALL_CATEGORIES:
        cat_dir = assets_dir / category
        if cat_dir.is_symlink():
            raise ValueError(f"Symlinked assets category directory is forbidden: {cat_dir}")
        _, u, r, n = _reconcile_category(
            category,
            cat_dir,
            desired_by_cat[category],
            kind_label="asset",
            copy_verb="Staging",
            dry_run=dry_run,
        )
        updated += u
        removed += r
        unchanged += n
    return updated, removed, unchanged


def generate_lockfile(assets_dir: Path) -> ModpackLock:
    """Generate a deterministic ModpackLock by hashing all jars under assets_dir."""
    if not assets_dir.is_dir():
        raise FileNotFoundError(f"Assets directory does not exist: {assets_dir}")

    mods = [
        LockedMod(
            category=category,
            filename=filename,
            sha256=sha256_hex,
            size=size,
        )
        for category, filename, _, sha256_hex, size in _scan_modpack_jars(assets_dir)
    ]
    return validate_lock_data(
        {
            "schema_version": LOCK_SCHEMA_VERSION,
            "mods": [mod.to_dict() for mod in mods],
        }
    )


def sync_modpack_from_lock(
    lock: ModpackLock,
    modpack_dir: Path,
    assets_dir: Path,
    *,
    categories: tuple[str, ...] = ALL_CATEGORIES,
    dry_run: bool = False,
) -> tuple[set[str], int, int, int]:
    """Reconcile modpack_dir/<category>/ from assets_dir/<category>/ matching lock."""
    if not assets_dir.is_dir():
        raise FileNotFoundError(f"Assets directory does not exist: {assets_dir}")

    if not dry_run:
        modpack_dir.mkdir(parents=True, exist_ok=True)
        os.chmod(modpack_dir, 0o755)

    changed_categories: set[str] = set()
    updated = removed = unchanged = 0

    for category in categories:
        assets_cat_dir = assets_dir / category
        if assets_cat_dir.is_symlink():
            raise ValueError(f"Symlinked assets category directory is forbidden: {assets_cat_dir}")
        desired = {
            mod.filename: _DesiredJar(
                src_path=assets_cat_dir / mod.filename,
                sha256=mod.sha256,
                size=mod.size,
                verify_before_copy=True,
            )
            for mod in lock.mods
            if mod.category == category
        }
        cat_changed, u, r, n = _reconcile_category(
            category,
            modpack_dir / category,
            desired,
            kind_label="mod",
            copy_verb="Copying",
            dry_run=dry_run,
        )
        if cat_changed:
            changed_categories.add(category)
        updated += u
        removed += r
        unchanged += n

    return changed_categories, updated, removed, unchanged
