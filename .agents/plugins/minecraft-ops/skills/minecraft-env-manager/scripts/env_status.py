#!/usr/bin/env python3
"""Inspect Docker container status for local, prod, and wireguard environments."""

from __future__ import annotations

import json
import subprocess
import sys

CONTAINERS: dict[str, list[str]] = {
    "local": ["mc-forge-local", "mc-modsync-api-local"],
    "prod": ["mc-forge-server", "mc-modsync-api"],
    "wireguard": ["mc-wireguard-tunnel"],
}


def inspect_container(name: str) -> dict[str, str]:
    """Return status and health for a single container without reading .env files."""
    cmd = [
        "docker",
        "inspect",
        "--format",
        "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
        name,
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except FileNotFoundError as exc:
        raise RuntimeError("docker CLI not found in PATH") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Timed out inspecting container '{name}'") from exc

    if result.returncode != 0:
        stderr = result.stderr.strip()
        if "No such object" in stderr or "No such container" in stderr:
            return {"container": name, "status": "not_created", "health": "none"}
        raise RuntimeError(f"docker inspect failed for '{name}': {stderr}")

    raw = result.stdout.strip()
    status, _, health = raw.partition("|")
    return {
        "container": name,
        "status": status or "unknown",
        "health": health or "none",
    }


def main() -> int:
    report: dict[str, list[dict[str, str]]] = {}
    try:
        for env_name, names in CONTAINERS.items():
            report[env_name] = [inspect_container(name) for name in names]
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
