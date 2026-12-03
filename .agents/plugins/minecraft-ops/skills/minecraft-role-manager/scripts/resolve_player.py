#!/usr/bin/env python3
"""Resolve a player's exact nickname case and UUID from local or prod usercache.json."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

NICKNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{1,16}$")


def find_repo_root(start: Path) -> Path:
    """Walk upward from start to locate the repo root."""
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "mods").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate repo root above {start}")


REPO_ROOT = find_repo_root(Path(__file__).resolve().parent)


def get_usercache_file(env: str = "local") -> Path:
    """Return usercache.json path for the target environment."""
    if env == "local":
        local_env = os.environ.get("MC_LOCAL_DIR", "").strip()
        local_dir = Path(local_env) if local_env else REPO_ROOT / "deploy" / "local"
        return local_dir / "data" / "usercache.json"
    if env == "prod":
        prod_env = os.environ.get("MC_PROD_DIR", "").strip()
        prod_dir = Path(prod_env) if prod_env else REPO_ROOT / "deploy" / "prod"
        return prod_dir / "data" / "usercache.json"
    raise ValueError(f"Unknown env '{env}' (expected 'local' or 'prod').")


def resolve_player(nickname: str, env: str = "local") -> dict[str, str | None]:
    """Match nickname case-insensitively against data/usercache.json."""
    usercache_file = get_usercache_file(env)
    if usercache_file.is_file():
        try:
            cache = json.loads(usercache_file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            cache = []
        if isinstance(cache, list):
            for entry in cache:
                if not isinstance(entry, dict):
                    continue
                name = entry.get("name")
                if isinstance(name, str) and name.lower() == nickname.lower():
                    uuid = entry.get("uuid")
                    return {
                        "name": name,
                        "uuid": uuid if isinstance(uuid, str) else None,
                    }
    return {"name": nickname, "uuid": None}


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Resolve a player's exact nickname and UUID from data/usercache.json."
    )
    parser.add_argument("nickname", help="Player's Minecraft nickname (1-16 chars: A-Z, a-z, 0-9, _)")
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

    if not NICKNAME_PATTERN.fullmatch(args.nickname):
        parser.error(
            f"Invalid nickname '{args.nickname}'. Must be 1-16 characters (letters, digits, underscore)."
        )

    print(json.dumps(resolve_player(args.nickname, env=args.env)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
