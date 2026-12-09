#!/usr/bin/env python3
"""One-way deterministic configuration placement for Just Enough Items (JEI).

Places static configuration from `mods/jei/configs/` into `data/`:
- `config/jei/server/world/default/jei-server.ini` -> `data/config/jei/server/world/default/jei-server.ini`
- `world/serverconfig/jei/jei-server.ini` -> `data/world/serverconfig/jei/jei-server.ini`

Validates INI schema via Pydantic v2 (`JeiServerConfig`), cheat permission flags,
cross-file consistency, runtime state isolation, and secret guards before touching `data/`.
"""

from __future__ import annotations

import configparser
import sys
from pathlib import Path

MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from jei.schema import (  # noqa: E402
    DEFAULT_REL_PATH,
    SERVER_REL_PATH,
    JeiServerConfig,
)

from _bridge import (  # noqa: E402
    DEFAULT_FORBIDDEN_SUFFIXES,
    apply_static_files,
    resolve_data_dir,
    run_sync_cli,
    validate_static_configs,
)

REPO_ROOT = MOD_DIR.parent.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)

STATIC_FILES: dict[str, tuple[str, ...]] = {
    DEFAULT_REL_PATH: ("config", "jei", "server", "world", "default", "jei-server.ini"),
    SERVER_REL_PATH: ("world", "serverconfig", "jei", "jei-server.ini"),
}

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "logs",
    "mods",
    "playerdata",
    "region",
    "entities",
    "poi",
    "jei-client.ini",
    "blacklist.cfg",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = DEFAULT_FORBIDDEN_SUFFIXES


def _extract_permissions_map(raw_text: str) -> dict[str, str]:
    """Parse raw INI text and extract the [permissions] key-value pairs."""
    parser = configparser.ConfigParser()
    parser.optionxform = lambda optionstr: optionstr
    parser.read_string(raw_text)
    if "permissions" in parser:
        return dict(parser.items("permissions"))
    return {}


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in `mods/jei/configs/` before placement."""
    loaded_bytes = validate_static_configs(
        CONFIGS_DIR,
        STATIC_FILES,
        {
            DEFAULT_REL_PATH: JeiServerConfig,
            SERVER_REL_PATH: JeiServerConfig,
        },
        forbidden_names=FORBIDDEN_NAMES,
        forbidden_suffixes=FORBIDDEN_SUFFIXES,
    )

    # Consistency invariant: default template and active world serverconfig must match
    default_text = loaded_bytes[DEFAULT_REL_PATH].decode("utf-8")
    server_text = loaded_bytes[SERVER_REL_PATH].decode("utf-8")
    default_perms = _extract_permissions_map(default_text)
    server_perms = _extract_permissions_map(server_text)
    if default_perms != server_perms:
        raise ValueError(
            f"JEI server config consistency invariant violation: '{DEFAULT_REL_PATH}' "
            f"({default_perms}) and '{SERVER_REL_PATH}' ({server_perms}) have divergent "
            "[permissions] settings. Both must remain identical so default world creation "
            "and active world cheat permissions never drift."
        )

    return loaded_bytes


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated JEI static files into `DATA_DIR`."""
    return apply_static_files(STATIC_FILES, DATA_DIR, loaded_bytes, dry_run)


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "jei",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place JEI static configs into data/.",
    )


if __name__ == "__main__":
    sys.exit(main())
