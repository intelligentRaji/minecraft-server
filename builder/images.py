"""Docker image definitions shared with CI, and local image builds (`python3 -m builder build`)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

IMAGE_SPECS: tuple[dict[str, str], ...] = (
    {"image": "mc-server", "context": "server", "dockerfile": "server/Dockerfile"},
    {"image": "modsync-api", "context": "modsync_api", "dockerfile": "modsync_api/Dockerfile"},
)
IMAGE_NAMES: tuple[str, ...] = tuple(spec["image"] for spec in IMAGE_SPECS)
DEFAULT_REGISTRY = "ghcr.io/intelligentraji"
DEFAULT_TAG = "dev"

CommandRunner = Callable[[list[str]], int]


def _default_run(cmd: list[str]) -> int:
    return subprocess.run(cmd, check=False).returncode


def select_image_specs(names: Sequence[str]) -> list[dict[str, str]]:
    """Return specs for the requested image names in canonical order (all images when names is empty)."""
    unknown = sorted(set(names) - set(IMAGE_NAMES))
    if unknown:
        raise ValueError(f"Unknown image(s): {', '.join(unknown)}. Choose from: {', '.join(IMAGE_NAMES)}.")
    wanted = set(names) or set(IMAGE_NAMES)
    return [spec for spec in IMAGE_SPECS if spec["image"] in wanted]


def image_ref(registry: str, image: str, tag: str) -> str:
    """Return the full image reference, e.g. ghcr.io/owner/mc-server:local."""
    return f"{registry.rstrip('/')}/{image}:{tag}"


def build_commands(repo_root: Path, names: Sequence[str], *, registry: str, tag: str) -> list[list[str]]:
    """Return the `docker build` commands for the requested images, using the same contexts as CI."""
    return [
        [
            "docker",
            "build",
            "--tag",
            image_ref(registry, spec["image"], tag),
            "--file",
            str(repo_root / spec["dockerfile"]),
            str(repo_root / spec["context"]),
        ]
        for spec in select_image_specs(names)
    ]


def build_images(
    repo_root: Path,
    names: Sequence[str],
    *,
    registry: str = DEFAULT_REGISTRY,
    tag: str = DEFAULT_TAG,
    dry_run: bool = False,
    runner: CommandRunner = _default_run,
) -> int:
    """Build the requested images in order, stopping at the first failure; return its exit code."""
    for cmd in build_commands(repo_root, names, registry=registry, tag=tag):
        print(("[DRY-RUN] " if dry_run else "+ ") + " ".join(cmd), flush=True)
        if dry_run:
            continue
        code = runner(cmd)
        if code != 0:
            return code
    return 0
