#!/usr/bin/env python3
"""One-way deterministic configuration placement for LuckPerms.

Places static configurations from `mods/luckperms/configs/` into `data/config/luckperms/`:
- Validates server invariants, runtime state isolation, and secret guards before touching `data/`.
- Atomically replaces pure static files (`contexts.json`, `luckperms.conf`) when SHA-256 differs.
- Never reads, copies, or modifies excluded runtime databases/directories (`luckperms-h2-v2.mv.db`,
  `libs/`, `translations/`, `*-storage/`, `logs/`).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

# Deterministic zero-walk path resolution (mods/luckperms/sync.py -> repo root)
MOD_DIR = Path(__file__).resolve().parent
MODS_DIR = MOD_DIR.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from luckperms.schema import (  # noqa: E402
    LuckPermsConfConfig,
    LuckPermsContextsConfig,
)

from _bridge import (  # noqa: E402
    check_forbidden_entries,
    collect_config_files,
    resolve_data_dir,
    run_sync_cli,
    scan_mapping_for_secrets,
    scan_text_for_secrets,
    validate_pydantic_model,
)
from _bridge import (  # noqa: E402
    sync_static_file as bridge_sync_static_file,
)

REPO_ROOT = MODS_DIR.parent
CONFIGS_DIR = MOD_DIR / "configs"
DATA_DIR = resolve_data_dir(REPO_ROOT)
TARGET_DIR = DATA_DIR / "config" / "luckperms"

STATIC_FILES: tuple[str, ...] = (
    "contexts.json",
    "luckperms.conf",
)

FORBIDDEN_NAMES: frozenset[str] = frozenset({
    "luckperms-h2-v2.mv.db",
    "libs",
    "translations",
    "yaml-storage",
    "json-storage",
    "hocon-storage",
    "toml-storage",
    "logs",
})

FORBIDDEN_SUFFIXES: tuple[str, ...] = (
    ".mv.db",
    ".trace.db",
    ".lock.db",
    ".db",
    ".jar",
)


def strip_hocon_comments(text: str) -> str:
    """Strip `#` and `//` HOCON comments while preserving quoted string contents."""
    out_lines: list[str] = []
    for line in text.splitlines():
        in_quotes = False
        escaped = False
        cut_idx = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if escaped:
                escaped = False
            elif ch == "\\" and in_quotes:
                escaped = True
            elif ch == '"':
                in_quotes = not in_quotes
            elif not in_quotes and (ch == "#" or (ch == "/" and i + 1 < len(line) and line[i + 1] == "/")):
                cut_idx = i
                break
            i += 1
        out_lines.append(line[:cut_idx])
    return "\n".join(out_lines)


def extract_hocon_block(clean_text: str, block_name: str) -> str | None:
    """Return the inner body of a named HOCON `{ ... }` block, or None if not found."""
    match = re.search(rf"(?:^|\s){re.escape(block_name)}\s*\{{", clean_text)
    if not match:
        return None
    start = match.end()
    depth = 1
    in_quotes = False
    escaped = False
    i = start
    while i < len(clean_text):
        ch = clean_text[i]
        if escaped:
            escaped = False
        elif ch == "\\" and in_quotes:
            escaped = True
        elif ch == '"':
            in_quotes = not in_quotes
        elif not in_quotes:
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return clean_text[start:i]
        i += 1
    return None


def extract_hocon_scalar(clean_text: str, key: str) -> str | None:
    """Extract a scalar string or unquoted token value for `key = value` in HOCON text."""
    pattern = re.compile(rf'(?:^|\n)\s*{re.escape(key)}\s*=\s*(?:"([^"]*)"|([^\s\n{{}}\[\]]+))')
    match = pattern.search(clean_text)
    if not match:
        return None
    return match.group(1) if match.group(1) is not None else match.group(2)


def extract_hocon_list(clean_text: str, key: str) -> list[str] | None:
    """Extract a list of strings for `key = [ ... ]` in HOCON text."""
    match = re.search(rf"(?:^|\n)\s*{re.escape(key)}\s*=\s*\[(.*?)\]", clean_text, re.DOTALL)
    if not match:
        return None
    body = match.group(1)
    return re.findall(r'"([^"]*)"', body)


def parse_luckperms_conf_invariants(raw_text: str) -> dict[str, object]:
    """Extract the schema-validated subset of HOCON `luckperms.conf` into a dict."""
    clean = strip_hocon_comments(raw_text)

    data_block = extract_hocon_block(clean, "data")
    data_payload: dict[str, object] | None = None
    if data_block is not None:
        data_payload = {
            "password": extract_hocon_scalar(data_block, "password"),
            "mongodb-connection-uri": extract_hocon_scalar(data_block, "mongodb-connection-uri"),
        }

    redis_block = extract_hocon_block(clean, "redis")
    redis_payload: dict[str, object] | None = None
    if redis_block is not None:
        redis_payload = {
            "password": extract_hocon_scalar(redis_block, "password"),
        }

    rabbitmq_block = extract_hocon_block(clean, "rabbitmq")
    rabbitmq_payload: dict[str, object] | None = None
    if rabbitmq_block is not None:
        rabbitmq_payload = {
            "enabled": (extract_hocon_scalar(rabbitmq_block, "enabled") or "false").lower() == "true",
            "password": extract_hocon_scalar(rabbitmq_block, "password"),
        }

    meta_block = extract_hocon_block(clean, "meta-formatting")
    prefix_block = extract_hocon_block(meta_block, "prefix") if meta_block is not None else None
    suffix_block = extract_hocon_block(meta_block, "suffix") if meta_block is not None else None

    return {
        "storage-method": extract_hocon_scalar(clean, "storage-method"),
        "data": data_payload,
        "redis": redis_payload,
        "rabbitmq": rabbitmq_payload,
        "meta-formatting": {
            "prefix": {
                "format": extract_hocon_list(prefix_block, "format") if prefix_block is not None else None,
            },
            "suffix": {
                "format": extract_hocon_list(suffix_block, "format") if suffix_block is not None else None,
            },
        },
    }


def validate_configs() -> dict[str, bytes]:
    """Validate all static config files in mods/luckperms/configs/ before placement."""
    if not CONFIGS_DIR.is_dir():
        raise RuntimeError(f"Missing configs directory: {CONFIGS_DIR}")

    errors = check_forbidden_entries(
        CONFIGS_DIR,
        FORBIDDEN_NAMES,
        FORBIDDEN_SUFFIXES,
        suffix_label="binary/database",
    )
    config_files, collect_errors = collect_config_files(CONFIGS_DIR)
    errors.extend(collect_errors)

    expected_files = set(STATIC_FILES)
    actual_files = set(config_files.keys())

    missing = sorted(expected_files - actual_files)
    unexpected = sorted(actual_files - expected_files)
    if missing:
        errors.append(f"Missing expected config files in configs/: {', '.join(missing)}")
    if unexpected:
        errors.append(f"Unexpected files in configs/: {', '.join(unexpected)}")

    loaded_bytes: dict[str, bytes] = {}
    for rel in sorted(actual_files & expected_files):
        raw_bytes = config_files[rel].read_bytes()
        loaded_bytes[rel] = raw_bytes
        raw_text = raw_bytes.decode("utf-8")

        if rel == "contexts.json":
            try:
                ctx_data = json.loads(raw_text)
            except Exception as exc:
                errors.append(f"contexts.json: invalid JSON ({exc})")
                continue

            errors.extend(scan_mapping_for_secrets(ctx_data, rel))
            errors.extend(validate_pydantic_model(ctx_data, LuckPermsContextsConfig, rel))
        elif rel == "luckperms.conf":
            errors.extend(scan_text_for_secrets(raw_text, rel))
            parsed_conf = parse_luckperms_conf_invariants(raw_text)
            errors.extend(validate_pydantic_model(parsed_conf, LuckPermsConfConfig, rel))

    if errors:
        raise ValueError("Pre-flight validation failed:\n  - " + "\n  - ".join(errors))

    return loaded_bytes


def apply_configs(loaded_bytes: dict[str, bytes], dry_run: bool) -> tuple[int, int]:
    """Place validated LuckPerms static files into `TARGET_DIR`."""
    changed = 0
    unchanged = 0
    for rel in STATIC_FILES:
        dst_path = TARGET_DIR / rel
        if bridge_sync_static_file(dst_path, loaded_bytes[rel], dry_run=dry_run):
            action = "Would update (static)" if dry_run else "Updated (static)"
            print(f"  [{action}] {rel}")
            changed += 1
        else:
            unchanged += 1
    return changed, unchanged


def main(argv: list[str] | None = None) -> int:
    return run_sync_cli(
        "luckperms",
        validate_configs,
        apply_configs,
        argv=argv,
        description="Validate and atomically place LuckPerms static configs into data/config/luckperms/.",
    )


if __name__ == "__main__":
    sys.exit(main())
