#!/usr/bin/env python3
"""Reusable RCON helper for executing commands against mc-forge-local or mc-forge-server."""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path

ENV_CONTAINERS: dict[str, str] = {
    "local": "mc-forge-local",
    "prod": "mc-forge-server",
}
DEFAULT_TIMEOUT_SECONDS = 30


def find_repo_root(start: Path) -> Path:
    """Walk upward from start to locate the repo root."""
    for candidate in (start, *start.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "server" / "mods").is_dir():
            return candidate
    raise RuntimeError(f"Could not locate repo root above {start}")


REPO_ROOT = find_repo_root(Path(__file__).resolve().parent)


def run_rcon_batch(
    commands: list[str],
    dry_run: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    env: str = "local",
) -> str:
    """Execute one or more Minecraft commands sequentially via rcon-cli."""
    if env not in ENV_CONTAINERS:
        raise ValueError(f"Unknown env '{env}' (expected 'local' or 'prod').")
    container_name = ENV_CONTAINERS[env]

    cleaned = [cmd.strip().lstrip("/") for cmd in commands if cmd.strip()]
    if not cleaned:
        raise ValueError("At least one non-empty RCON command is required.")

    outputs: list[str] = []
    for cmd in cleaned:
        full_cmd = ["docker", "exec", container_name, "rcon-cli", cmd]
        if dry_run:
            print(f"[dry-run] {shlex.join(full_cmd)}")
            continue

        try:
            result = subprocess.run(
                full_cmd,
                cwd=REPO_ROOT,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except FileNotFoundError as exc:
            raise RuntimeError(f"Required executable not found: {full_cmd[0]}") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"RCON command timed out after {timeout}s: {shlex.join(full_cmd)}") from exc

        if result.returncode != 0:
            stderr = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(
                f"RCON failed ({shlex.join(full_cmd)}): {stderr} (is '{container_name}' running?)"
            )
        if result.stdout.strip():
            outputs.append(result.stdout.strip())
    return "\n".join(outputs)


def run_rcon(
    command: str,
    dry_run: bool = False,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    env: str = "local",
) -> str:
    """Execute a single Minecraft command via rcon-cli."""
    return run_rcon_batch([command], dry_run=dry_run, timeout=timeout, env=env)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Execute one or more Minecraft commands via RCON on local (mc-forge-local) or prod (mc-forge-server)."
        )
    )
    parser.add_argument(
        "commands",
        nargs="+",
        help="Minecraft server command(s) to run (without leading '/')",
    )
    parser.add_argument(
        "--env",
        choices=("local", "prod"),
        default="local",
        help="Target server environment: local (mc-forge-local, default) or prod (mc-forge-server)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the docker exec rcon-cli command without executing it",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"Command timeout in seconds (default: {DEFAULT_TIMEOUT_SECONDS})",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        output = run_rcon_batch(args.commands, dry_run=args.dry_run, timeout=args.timeout, env=args.env)
        if output:
            print(output)
    except (RuntimeError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
