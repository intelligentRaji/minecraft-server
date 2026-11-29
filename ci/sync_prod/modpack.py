"""Production modpack promotion from dev modpack jars."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from .fs import atomic_copy_file, default_source_modpack_dir, sha256_file
from .reload import DEFAULT_RELOAD_URL, trigger_prod_reload

ALL_CATEGORIES: tuple[str, ...] = ("server-client", "server-only", "client-only")
SERVER_CATEGORIES: frozenset[str] = frozenset({"server-client", "server-only"})


def parse_categories(raw: str | None) -> tuple[str, ...]:
    """Validate and normalize a comma-separated subset of modpack categories."""
    if raw is None:
        return ALL_CATEGORIES

    requested = [part.strip() for part in raw.split(",") if part.strip()]
    if not requested:
        raise ValueError("Invalid --categories: at least one category is required.")

    unknown = [cat for cat in requested if cat not in ALL_CATEGORIES]
    if unknown:
        raise ValueError(
            f"Unknown category/categories {unknown!r}; expected a subset of {', '.join(ALL_CATEGORIES)}."
        )

    deduped: list[str] = []
    for cat in requested:
        if cat not in deduped:
            deduped.append(cat)
    return tuple(deduped)


def _collect_jars(directory: Path) -> dict[str, Path]:
    if not directory.is_dir():
        return {}
    return {
        entry.name: entry
        for entry in sorted(directory.iterdir(), key=lambda p: p.name)
        if entry.suffix == ".jar" and (entry.is_file() or entry.is_symlink())
    }


def _sync_category_jars(src_cat: Path, dst_cat: Path, *, dry_run: bool) -> tuple[bool, int, int, int]:
    if not dry_run:
        dst_cat.mkdir(parents=True, exist_ok=True)
        os.chmod(dst_cat, 0o755)

    src_jars = {
        name: path
        for name, path in _collect_jars(src_cat).items()
        if not path.is_symlink() and path.is_file()
    }
    dst_jars = _collect_jars(dst_cat)

    changed = False
    updated = 0
    removed = 0
    unchanged = 0

    for name, src_jar in src_jars.items():
        dst_jar = dst_cat / name
        if (
            dst_jar.exists()
            and not dst_jar.is_symlink()
            and dst_jar.is_file()
            and dst_jar.stat().st_size == src_jar.stat().st_size
            and sha256_file(dst_jar) == sha256_file(src_jar)
        ):
            unchanged += 1
            if not dry_run and (dst_jar.stat().st_mode & 0o777) != 0o644:
                os.chmod(dst_jar, 0o644)
            continue

        changed = True
        updated += 1
        if not dry_run:
            if dst_jar.is_symlink():
                dst_jar.unlink()
            atomic_copy_file(src_jar, dst_jar, 0o644)

    for name, dst_jar in dst_jars.items():
        if name not in src_jars:
            changed = True
            removed += 1
            if not dry_run:
                dst_jar.unlink()

    return changed, updated, removed, unchanged


def _handle_post_promote_reload(
    prod_dir: Path,
    changed_categories: set[str],
    *,
    dry_run: bool,
    reload_api: bool,
    reload_url: str,
) -> None:
    if changed_categories & SERVER_CATEGORIES:
        print(
            "WARNING: Server mods (server-client/server-only) changed. "
            "Run 'make prod-update' so mc-forge-server restarts and syncs data/mods/ before reloading modsync-api.",
            file=sys.stderr,
        )
        if reload_api:
            raise RuntimeError(
                "Refusing --reload because server-client or server-only mods changed; "
                "run 'make prod-update' to restart mc before reloading modsync-api."
            )
    elif reload_api:
        if dry_run:
            print(f"[DRY-RUN] Would POST {reload_url} using MODSYNC_ADMIN_TOKEN from {prod_dir / '.env'}.")
        else:
            resp_body = trigger_prod_reload(prod_dir, reload_url=reload_url)
            print(f"Reloaded modsync-api: {resp_body or 'ok'}")
    elif "client-only" in changed_categories:
        print("Client-only mods changed; run 'make prod-reload' to refresh modsync-api without restarting mc.")

    if changed_categories:
        print(
            "Reminder: run Google Drive sync for production: "
            "python3 .agents/plugins/minecraft-manager/skills/minecraft-gdrive-sync/"
            "scripts/sync_mods_drive.py --env prod"
        )


def promote_mods(
    repo_root: Path,
    prod_dir: Path,
    *,
    source_modpack_dir: Path | None = None,
    categories: tuple[str, ...] = ALL_CATEGORIES,
    dry_run: bool = False,
    reload_api: bool = False,
    reload_url: str = DEFAULT_RELOAD_URL,
) -> tuple[set[str], int, int, int]:
    """Mirror modpack jars from <repo>/deploy/dev/modpack/ into <prod-dir>/modpack/."""
    deployed_commit_file = prod_dir / ".deployed-commit"
    if not deployed_commit_file.is_file():
        raise RuntimeError(
            f"Missing {deployed_commit_file}. Run with --init first to initialize {prod_dir}."
        )

    src_modpack = default_source_modpack_dir(repo_root) if source_modpack_dir is None else source_modpack_dir
    if not src_modpack.is_dir():
        raise RuntimeError(f"Source modpack directory does not exist: {src_modpack}")

    dst_modpack = prod_dir / "modpack"
    if not dry_run:
        dst_modpack.mkdir(parents=True, exist_ok=True)
        os.chmod(dst_modpack, 0o755)

    changed_categories: set[str] = set()
    updated = 0
    removed = 0
    unchanged = 0

    for category in categories:
        cat_changed, cat_updated, cat_removed, cat_unchanged = _sync_category_jars(
            src_modpack / category,
            dst_modpack / category,
            dry_run=dry_run,
        )
        if cat_changed:
            changed_categories.add(category)
        updated += cat_updated
        removed += cat_removed
        unchanged += cat_unchanged

    prefix = "[DRY-RUN] " if dry_run else ""
    print(
        f"{prefix}Modpack promotion ({', '.join(categories)}): "
        f"{updated} added/updated, {removed} removed, {unchanged} unchanged."
    )

    _handle_post_promote_reload(
        prod_dir,
        changed_categories,
        dry_run=dry_run,
        reload_api=reload_api,
        reload_url=reload_url,
    )
    return changed_categories, updated, removed, unchanged
