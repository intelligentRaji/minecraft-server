"""Filesystem path resolution for datapack sync scripts and runtime data directories."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def resolve_datapacks_dir(server_root: Path = REPO_ROOT) -> Path:
    """Resolve datapacks directory from DATAPACKS_DIR or `<server_root>/datapacks`."""
    env_dir = os.environ.get("DATAPACKS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    return server_root / "datapacks"


def resolve_data_dir(
    server_root: Path = REPO_ROOT,
    data_dir: str | Path | None = None,
) -> Path:
    """Resolve the Minecraft runtime data directory containing mods/ and world/."""
    if data_dir is not None:
        raw_dir = str(data_dir).strip()
        if raw_dir:
            return Path(raw_dir)
    env_dir = os.environ.get("MC_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    if (server_root / "data").is_dir():
        return server_root / "data"
    container_data = Path("/data")
    if container_data.is_dir():
        return container_data
    if server_root.name == "server":
        return server_root.parent / "deploy" / "local" / "data"
    return server_root / "data"


def resolve_state_file(data_dir: Path) -> Path:
    """Return path to the managed-datapacks ledger stored outside `world/datapacks/`."""
    return data_dir / ".mc-sync-datapacks.json"
