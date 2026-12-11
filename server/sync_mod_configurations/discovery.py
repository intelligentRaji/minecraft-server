"""Discovery and filtering of mod sync scripts against delivered mods in data/mods/."""

from __future__ import annotations

import io
import sys
import tomllib
import zipfile
from pathlib import Path

from . import paths


def _extract_mod_ids_from_zip(zf: zipfile.ZipFile, *, include_jarjar: bool) -> set[str]:
    mod_ids: set[str] = set()
    if "META-INF/mods.toml" in zf.namelist():
        parsed = tomllib.loads(zf.read("META-INF/mods.toml").decode("utf-8", errors="replace"))
        for entry in parsed.get("mods", ()):
            if isinstance(entry, dict):
                mod_id = entry.get("modId")
                if isinstance(mod_id, str) and mod_id.strip():
                    mod_ids.add(mod_id.strip().lower())

    if include_jarjar:
        for name in zf.namelist():
            if name.startswith("META-INF/jarjar/") and name.lower().endswith(".jar"):
                with zipfile.ZipFile(io.BytesIO(zf.read(name))) as nested_zf:
                    mod_ids.update(_extract_mod_ids_from_zip(nested_zf, include_jarjar=False))
    return mod_ids


def extract_mod_ids_from_jar(jar_path: Path) -> set[str]:
    """Extract lowercase Forge modId values declared inside jar_path."""
    try:
        with zipfile.ZipFile(jar_path) as zf:
            return _extract_mod_ids_from_zip(zf, include_jarjar=True)
    except (zipfile.BadZipFile, tomllib.TOMLDecodeError, OSError) as exc:
        print(
            f"WARNING: Skipping mod metadata inspection for '{jar_path.name}': {exc}",
            file=sys.stderr,
        )
        return set()


def discover_delivered_mod_ids(data_mods_dir: Path) -> set[str]:
    """Return lowercase modId values present in delivered *.jar files under data_mods_dir."""
    if not data_mods_dir.is_dir():
        return set()

    mod_ids: set[str] = set()
    for entry in sorted(data_mods_dir.iterdir(), key=lambda p: p.name):
        if entry.is_symlink() or not entry.is_file() or entry.suffix.lower() != ".jar":
            continue
        mod_ids.update(extract_mod_ids_from_jar(entry))
    return mod_ids


def discover_sync_scripts(
    mod_slug: str | None,
    mods_dir: Path | None = None,
    server_root: Path | None = None,
) -> list[Path]:
    """Return sorted list of mods/<slug>/sync.py scripts to execute."""
    resolved_root = paths.REPO_ROOT if server_root is None else server_root
    resolved_mods = paths.resolve_mods_dir(resolved_root) if mods_dir is None else mods_dir
    if not resolved_mods.is_dir():
        return []

    if mod_slug is not None:
        script = resolved_mods / mod_slug / "sync.py"
        if not script.is_file():
            try:
                display_path = script.relative_to(resolved_root)
            except ValueError:
                display_path = script
            raise FileNotFoundError(f"Mod sync script not found for '{mod_slug}': {display_path}")
        return [script]

    return sorted(
        path
        for path in resolved_mods.glob("*/sync.py")
        if path.is_file() and not path.is_symlink()
    )


def resolve_slice_mod_id(slice_dir: Path) -> str:
    """Return the modId a slice configures: `mod_id` from slice.toml, else the folder name."""
    manifest = slice_dir / "slice.toml"
    if not manifest.is_file():
        return slice_dir.name.lower()
    mod_id = tomllib.loads(manifest.read_text(encoding="utf-8")).get("mod_id")
    if not isinstance(mod_id, str) or not mod_id.strip():
        raise ValueError(f"{slice_dir.name}/slice.toml must define a non-empty string 'mod_id'.")
    return mod_id.strip().lower()


def filter_scripts_for_delivered_mods(
    scripts: list[Path],
    delivered_mod_ids: set[str],
) -> tuple[list[Path], list[str]]:
    """Keep only sync scripts whose slice targets a mod delivered in data/mods/."""
    selected: list[Path] = []
    omitted: list[str] = []
    for script in scripts:
        slug = script.parent.name
        if resolve_slice_mod_id(script.parent) in delivered_mod_ids:
            selected.append(script)
        else:
            omitted.append(slug)
    return selected, omitted
