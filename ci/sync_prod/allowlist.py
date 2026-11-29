"""Allowlist rules mapping repository paths into production runtime layout."""

from __future__ import annotations

from pathlib import PurePosixPath

EXCLUDED_PATH_PARTS: frozenset[str] = frozenset({"__pycache__", ".venv", ".agents", "tests", ".git"})


def map_allowlist_path(rel_path: PurePosixPath) -> PurePosixPath | None:
    """Map a git-archive relative path to its <prod-dir>/runtime/ target path, or None if excluded."""
    parts = rel_path.parts
    if not parts or ".." in parts or rel_path.is_absolute():
        return None
    if any(part in EXCLUDED_PATH_PARTS for part in parts):
        return None

    if rel_path == PurePosixPath("deploy/prod/docker-compose.prod.yml"):
        return PurePosixPath("docker-compose.yml")
    if rel_path == PurePosixPath("server/sync_mods.py"):
        return PurePosixPath("sync_mods.py")
    if rel_path == PurePosixPath("server/sync_mod_configurations.py"):
        return PurePosixPath("sync_mod_configurations.py")

    if len(parts) == 4 and parts[:3] == ("server", "mods", "_bridge") and parts[3].endswith(".py"):
        return PurePosixPath("mods/_bridge") / parts[3]

    if (
        len(parts) >= 4
        and parts[0] == "server"
        and parts[1] == "mods"
        and parts[2] not in ("_bridge", "__pycache__")
        and not parts[2].startswith(".")
    ):
        slug = parts[2]
        if len(parts) == 4 and parts[3] == "sync.py":
            return PurePosixPath("mods") / slug / "sync.py"
        if parts[3] == "configs" and len(parts) >= 5:
            return PurePosixPath("mods") / slug / "configs" / PurePosixPath(*parts[4:])
        return None

    if len(parts) >= 2 and parts[0] == "modsync_api":
        if len(parts) == 2 and parts[1] in ("Dockerfile", ".dockerignore", "pyproject.toml"):
            return PurePosixPath("modsync_api") / parts[1]
        if len(parts) >= 3 and parts[1] == "app" and rel_path.suffix not in (".pyc", ".pyo"):
            return PurePosixPath("modsync_api") / PurePosixPath(*parts[1:])
        return None

    return None
