"""Docker image definitions shared with CI, and local image builds (`python3 -m builder build`)."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager
from pathlib import Path

# `stage`: space-separated repo-root files copied into the build context before building (CI does the
# same with `cp`), so the plain `docker build` legacy builder works without extra build contexts.
IMAGE_SPECS: tuple[dict[str, str], ...] = (
    {"image": "mc-server", "context": "server", "dockerfile": "server/Dockerfile", "stage": ""},
    {
        "image": "modsync-api",
        "context": "modsync_api",
        "dockerfile": "modsync_api/Dockerfile",
        "stage": "modpack.lock.json",
    },
    {"image": "mc-ai-sidecar", "context": "mc-ai-sidecar", "dockerfile": "mc-ai-sidecar/Dockerfile", "stage": ""},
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


def staged_files(spec: dict[str, str]) -> list[str]:
    """Return the repo-root files the image needs copied into its build context."""
    return spec.get("stage", "").split()


@contextmanager
def staged_context(repo_root: Path, spec: dict[str, str]) -> Generator[None]:
    """Copy the spec's staged files into its build context, removing the copies afterwards."""
    copies: list[Path] = []
    try:
        for name in staged_files(spec):
            target = repo_root / spec["context"] / Path(name).name
            shutil.copyfile(repo_root / name, target)
            copies.append(target)
        yield
    finally:
        for target in copies:
            target.unlink(missing_ok=True)


def image_ref(registry: str, image: str, tag: str) -> str:
    """Return the full image reference, e.g. ghcr.io/owner/mc-server:local."""
    return f"{registry.rstrip('/')}/{image}:{tag}"


def build_command(repo_root: Path, spec: dict[str, str], *, registry: str, tag: str) -> list[str]:
    """Return the `docker build` command for one image, using the same context as CI."""
    return [
        "docker",
        "build",
        "--tag",
        image_ref(registry, spec["image"], tag),
        "--file",
        str(repo_root / spec["dockerfile"]),
        str(repo_root / spec["context"]),
    ]


def build_commands(repo_root: Path, names: Sequence[str], *, registry: str, tag: str) -> list[list[str]]:
    """Return the `docker build` commands for the requested images."""
    return [build_command(repo_root, spec, registry=registry, tag=tag) for spec in select_image_specs(names)]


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
    for spec in select_image_specs(names):
        cmd = build_command(repo_root, spec, registry=registry, tag=tag)
        prefix = "[DRY-RUN] " if dry_run else "+ "
        for name in staged_files(spec):
            print(f"{prefix}stage {name} -> {spec['context']}/", flush=True)
        print(prefix + " ".join(cmd), flush=True)
        if dry_run:
            continue
        with staged_context(repo_root, spec):
            code = runner(cmd)
        if code != 0:
            return code
    return 0
