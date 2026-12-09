"""Discovery and mod-dependency filtering of `datapacks/*/sync.py` scripts."""

from __future__ import annotations

from pathlib import Path

from datapacks._bridge.models import DatapackManifest
from datapacks._bridge.validation import load_manifest
from sync_mod_configurations.discovery import discover_delivered_mod_ids

from . import paths

__all__ = [
    "discover_delivered_mod_ids",
    "discover_sync_scripts",
    "filter_scripts_by_required_mods",
]


def discover_sync_scripts(
    datapack_slug: str | None,
    datapacks_dir: Path | None = None,
    server_root: Path | None = None,
) -> list[Path]:
    """Return sorted list of `datapacks/<slug>/sync.py` scripts to execute."""
    resolved_root = paths.REPO_ROOT if server_root is None else server_root
    resolved_dir = (
        paths.resolve_datapacks_dir(resolved_root)
        if datapacks_dir is None
        else datapacks_dir
    )
    if not resolved_dir.is_dir():
        if datapack_slug is not None:
            raise FileNotFoundError(
                f"Datapack sync script not found for '{datapack_slug}': "
                f"{resolved_dir / datapack_slug / 'sync.py'}"
            )
        return []

    if datapack_slug is not None:
        if datapack_slug.startswith("_"):
            raise FileNotFoundError(
                f"Datapack slug '{datapack_slug}' is reserved and not a syncable datapack."
            )
        script = resolved_dir / datapack_slug / "sync.py"
        if not script.is_file() or script.is_symlink():
            try:
                display_path = script.relative_to(resolved_root)
            except ValueError:
                display_path = script
            raise FileNotFoundError(
                f"Datapack sync script not found for '{datapack_slug}': {display_path}"
            )
        return [script]

    return sorted(
        path
        for path in resolved_dir.glob("*/sync.py")
        if path.is_file()
        and not path.is_symlink()
        and not path.parent.name.startswith("_")
    )


def filter_scripts_by_required_mods(
    scripts: list[Path],
    delivered_mod_ids: set[str],
) -> tuple[list[tuple[Path, DatapackManifest]], list[tuple[str, list[str]]]]:
    """Validate manifests and keep only datapacks whose `required_mods` are delivered."""
    selected: list[tuple[Path, DatapackManifest]] = []
    omitted: list[tuple[str, list[str]]] = []

    for script in scripts:
        datapack_dir = script.parent
        manifest = load_manifest(datapack_dir, expected_slug=datapack_dir.name)
        missing = [
            mod_id for mod_id in manifest.required_mods if mod_id.lower() not in delivered_mod_ids
        ]
        if missing:
            omitted.append((manifest.slug, missing))
        else:
            selected.append((script, manifest))

    return selected, omitted
