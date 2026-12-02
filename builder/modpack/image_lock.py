"""Read the modpack.lock.json baked into a modsync-api image."""

from __future__ import annotations

import subprocess
from collections.abc import Callable

from .schema import ModpackLock, parse_lock_bytes

IMAGE_LOCKFILE_PATH = "/app/modpack.lock.json"

ImageReader = Callable[[list[str]], subprocess.CompletedProcess[bytes]]


def _run(cmd: list[str]) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(cmd, capture_output=True, check=False)


def lockfile_command(image: str) -> list[str]:
    """`docker run` that prints the image's lockfile without starting the API or touching the network."""
    return ["docker", "run", "--rm", "--network", "none", "--entrypoint", "cat", image, IMAGE_LOCKFILE_PATH]


def load_lockfile_from_image(image: str, *, run: ImageReader = _run) -> ModpackLock:
    """Return the validated lockfile from `image` (docker pulls it first if it is not present locally)."""
    try:
        result = run(lockfile_command(image))
    except FileNotFoundError as exc:
        raise RuntimeError("docker is not installed or not on PATH") from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip() or "docker run failed"
        if "No such file" in detail:
            detail += " (the image predates the baked-in lockfile; pull or build a newer one)"
        raise RuntimeError(f"Could not read {IMAGE_LOCKFILE_PATH} from {image}: {detail}")
    try:
        return parse_lock_bytes(result.stdout)
    except ValueError as exc:
        raise ValueError(f"{image}:{IMAGE_LOCKFILE_PATH}: {exc}") from exc
