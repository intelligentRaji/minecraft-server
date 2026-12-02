"""Select which Docker images the publish-images workflow builds, based on what changed."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import PurePosixPath

from builder.images import IMAGE_SPECS, staged_files

from .github_env import GitHubContext
from .path_triggers import list_changed_files

WORKFLOW_FILE = ".github/workflows/publish-images.yml"
# Path parts and file names that never reach an image (the Dockerfiles strip tests).
IGNORED_PARTS: frozenset[str] = frozenset({"tests", "__pycache__"})

ChangedFilesLister = Callable[..., list[str] | None]


def _affects_images(path: str) -> bool:
    parts = PurePosixPath(path).parts
    if any(part in IGNORED_PARTS for part in parts):
        return False
    return not (parts and parts[-1].startswith("test_") and parts[-1].endswith(".py"))


def images_for_changed_paths(paths: list[str] | None) -> list[dict[str, str]]:
    """Return the images whose build context, Dockerfile, or staged repo-root files changed.

    All images are returned when the diff is unknown (None) or this workflow itself changed.
    """
    if paths is None:
        return [dict(spec) for spec in IMAGE_SPECS]
    normalized = [path.strip().removeprefix("./") for path in paths if path.strip()]
    if WORKFLOW_FILE in normalized:
        return [dict(spec) for spec in IMAGE_SPECS]
    relevant = [path for path in normalized if _affects_images(path)]
    return [dict(spec) for spec in IMAGE_SPECS if any(_belongs_to_image(path, spec) for path in relevant)]


def _belongs_to_image(path: str, spec: dict[str, str]) -> bool:
    return path == spec["dockerfile"] or path.startswith(f"{spec['context']}/") or path in staged_files(spec)


def resolve_publish_matrix_outputs(
    ctx: GitHubContext,
    *,
    list_changed: ChangedFilesLister = list_changed_files,
) -> dict[str, str]:
    """Build the GITHUB_OUTPUT mapping (matrix include JSON) for the current event."""
    if ctx.event_name in ("push", "pull_request"):
        changed = list_changed(event=ctx.event_name, before_sha=ctx.before_sha, base_ref=ctx.base_ref)
        items = images_for_changed_paths(changed)
    else:
        items = [dict(spec) for spec in IMAGE_SPECS]
    return {"include": json.dumps(items)}
