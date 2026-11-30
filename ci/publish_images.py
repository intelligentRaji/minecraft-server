"""Select Docker images for the publish-images workflow matrix."""

from __future__ import annotations

import json
import os
from collections.abc import Mapping

from .github_env import GitHubContext

IMAGE_SPECS: tuple[dict[str, str], ...] = (
    {"image": "mc-server", "context": "server", "dockerfile": "server/Dockerfile"},
    {"image": "modsync-api", "context": "modsync_api", "dockerfile": "modsync_api/Dockerfile"},
)


def parse_bool_flag(raw: str | bool | None, *, default: bool = False) -> bool:
    """Parse a workflow input/env boolean string safely."""
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    normalized = raw.strip().lower()
    if not normalized:
        return default
    return normalized == "true"


def select_publish_images(
    *,
    event_name: str,
    build_mc: bool = True,
    build_modsync_api: bool = True,
) -> list[dict[str, str]]:
    """Return matrix include items matching event type and workflow_call inputs."""
    if event_name != "workflow_call":
        return [dict(item) for item in IMAGE_SPECS]

    selected: list[dict[str, str]] = []
    if build_mc:
        selected.append(dict(IMAGE_SPECS[0]))
    if build_modsync_api:
        selected.append(dict(IMAGE_SPECS[1]))
    return selected


def resolve_publish_matrix_outputs(
    ctx: GitHubContext,
    env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Build GITHUB_OUTPUT mapping for publish-images matrix preparation."""
    source_env = os.environ if env is None else env
    build_mc = parse_bool_flag(source_env.get("BUILD_MC"), default=True)
    build_modsync_api = parse_bool_flag(source_env.get("BUILD_MODSYNC_API"), default=True)
    items = select_publish_images(
        event_name=ctx.event_name,
        build_mc=build_mc,
        build_modsync_api=build_modsync_api,
    )
    return {"include": json.dumps(items)}
