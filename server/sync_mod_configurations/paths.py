"""Filesystem path resolution for mod configuration scripts and runtime data directories."""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def resolve_mods_dir(server_root: Path = REPO_ROOT) -> Path:
    """Resolve mod configuration directory from MOD_CONFIGS_DIR, mod_configs/, or mods/."""
    env_dir = os.environ.get("MOD_CONFIGS_DIR", "").strip()
    if env_dir:
        return Path(env_dir)
    mod_configs = server_root / "mod_configs"
    if mod_configs.is_dir():
        return mod_configs
    return server_root / "mods"


def resolve_data_dir(
    server_root: Path = REPO_ROOT,
    data_dir: str | Path | None = None,
) -> Path:
    """Resolve the Minecraft runtime data directory containing mods/ and config/."""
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
