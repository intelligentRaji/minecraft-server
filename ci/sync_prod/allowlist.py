"""Allowlist rules mapping repository paths into runtime Docker build contexts."""

from __future__ import annotations

from pathlib import PurePosixPath

EXCLUDED_PATH_PARTS: frozenset[str] = frozenset({"__pycache__", ".venv", ".agents", "tests", ".git"})
SERVER_IMAGE_ROOT_FILES: frozenset[str] = frozenset({"Dockerfile", ".dockerignore", "docker-entrypoint.sh"})
PROD_COMPOSE_SOURCE = "deploy/prod/docker-compose.prod.yml"


def map_allowlist_path(
    rel_path: PurePosixPath,
    *,
    compose_source: str = PROD_COMPOSE_SOURCE,
) -> PurePosixPath | None:
    """Map a repository relative path to its <target-dir>/runtime/ path, or None if excluded."""
    parts = rel_path.parts
    if not parts or ".." in parts or rel_path.is_absolute():
        return None
    if any(part in EXCLUDED_PATH_PARTS for part in parts):
        return None

    if rel_path == PurePosixPath(compose_source):
        return PurePosixPath("docker-compose.yml")

    if len(parts) == 2 and parts[0] == "server" and parts[1] in SERVER_IMAGE_ROOT_FILES:
        return PurePosixPath("mc-server") / parts[1]

    if len(parts) == 3 and parts[:2] == ("server", "sync_mods") and parts[2].endswith(".py"):
        return PurePosixPath("mc-server/sync_mods") / parts[2]

    if len(parts) == 3 and parts[:2] == ("server", "sync_mod_configurations") and parts[2].endswith(".py"):
        return PurePosixPath("mc-server/sync_mod_configurations") / parts[2]

    if len(parts) == 4 and parts[:3] == ("server", "mods", "_bridge") and parts[3].endswith(".py"):
        return PurePosixPath("mc-server/mods/_bridge") / parts[3]

    if (
        len(parts) >= 4
        and parts[0] == "server"
        and parts[1] == "mods"
        and parts[2] not in ("_bridge", "__pycache__")
        and not parts[2].startswith(".")
    ):
        slug = parts[2]
        if len(parts) == 4 and parts[3] == "sync.py":
            return PurePosixPath("mc-server/mods") / slug / "sync.py"
        if parts[3] == "configs" and len(parts) >= 5:
            return PurePosixPath("mc-server/mods") / slug / "configs" / PurePosixPath(*parts[4:])
        return None

    if len(parts) >= 2 and parts[0] == "modsync_api":
        if len(parts) == 2 and parts[1] in ("Dockerfile", ".dockerignore", "pyproject.toml"):
            return PurePosixPath("modsync_api") / parts[1]
        if len(parts) >= 3 and parts[1] == "app" and rel_path.suffix not in (".pyc", ".pyo"):
            return PurePosixPath("modsync_api") / PurePosixPath(*parts[1:])
        return None

    return None
