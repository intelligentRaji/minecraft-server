#!/usr/bin/env python3
"""Search discovered Paradigm/LuckPerms permission nodes in local or prod discovered_permissions.json."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def find_repo_root(start: Path) -> Path:
    """Walk upward from start to locate the repo root."""
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "mods").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate repo root above {start}")


REPO_ROOT = find_repo_root(Path(__file__).resolve().parent)


def get_perms_file(env: str = "local") -> Path:
    """Return discovered_permissions.json path for the target environment."""
    if env == "local":
        local_env = os.environ.get("MC_LOCAL_DIR", "").strip()
        local_dir = Path(local_env) if local_env else REPO_ROOT / "deploy" / "local"
        data_dir = local_dir / "data"
    elif env == "prod":
        prod_env = os.environ.get("MC_PROD_DIR", "").strip()
        prod_dir = Path(prod_env) if prod_env else REPO_ROOT / "deploy" / "prod"
        data_dir = prod_dir / "data"
    else:
        raise ValueError(f"Unknown env '{env}' (expected 'local' or 'prod').")
    return data_dir / "config" / "paradigm" / "discovered_permissions.json"


def search_nodes(query: str, limit: int, env: str = "local") -> list[tuple[str, str]]:
    """Return matching (node, description) pairs sorted by node name."""
    perms_file = get_perms_file(env)
    if not perms_file.is_file():
        raise RuntimeError(f"Missing {perms_file} (has Paradigm started at least once?)")

    data = json.loads(perms_file.read_text(encoding="utf-8"))
    nodes = data.get("nodes", {})
    if not isinstance(nodes, dict):
        raise RuntimeError(f"Unexpected structure in {perms_file}: 'nodes' must be an object")

    needle = query.lower()
    matches: list[tuple[str, str]] = []
    for node_name in sorted(nodes):
        if needle in node_name.lower():
            meta = nodes[node_name]
            desc = meta.get("description", "") if isinstance(meta, dict) else ""
            matches.append((node_name, desc))
            if len(matches) >= limit:
                break
    return matches


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Search Paradigm discovered_permissions.json for LuckPerms nodes."
    )
    parser.add_argument("query", help="Substring to match against permission node names (e.g. 'kick', 'command.tp')")
    parser.add_argument("--limit", type=int, default=50, help="Max results to print (default: 50)")
    parser.add_argument(
        "--env",
        choices=("local", "prod"),
        required=True,
        help=(
            "Target environment (required): "
            "local ($MC_LOCAL_DIR/data, default deploy/local/data) or prod ($MC_PROD_DIR/data)"
        ),
    )
    args = parser.parse_args()

    try:
        matches = search_nodes(args.query, args.limit, env=args.env)
    except (RuntimeError, ValueError, json.JSONDecodeError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if not matches:
        print(f"No permission nodes matching '{args.query}'.")
        return 0

    for node_name, desc in matches:
        print(f"{node_name}: {desc}" if desc else node_name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
