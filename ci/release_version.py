"""Release version resolution and release/build gating."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .artifact_reuse import find_release_run
from .github_env import GitHubContext, tag_exists
from .path_triggers import list_changed_files

CLIENT_PYPROJECT_PATH = Path("client/pyproject.toml")
CLIENT_INIT_PATH = Path("client/src/modsync_client/__init__.py")
CLIENT_LOCK_PATH = Path("client/uv.lock")
CLIENT_PACKAGE_NAME = "modsync-client"
RELEASE_TAG_PREFIX = "client-v"
CLIENT_SHIPPED_PREFIXES = ("client/src/",)
CLIENT_SHIPPED_FILES = frozenset(
    {
        "client/pyproject.toml",
        "client/modsync.spec",
        "client/installer.iss",
    }
)
_INIT_VERSION_RE = re.compile(r'^__version__\s*=\s*["\']([^"\']+)["\']\s*$', re.MULTILINE)


@dataclass(frozen=True)
class ReleasePlan:
    """Outputs produced by prepare-release for downstream release jobs."""

    app_version: str
    tag_name: str
    should_release: bool
    artifact_run_id: str
    needs_build: bool

    def to_outputs(self) -> dict[str, str]:
        return {
            "app_version": self.app_version,
            "tag_name": self.tag_name,
            "should_release": "true" if self.should_release else "false",
            "artifact_run_id": self.artifact_run_id,
            "needs_build": "true" if self.needs_build else "false",
        }


def read_client_version(pyproject_path: Path = CLIENT_PYPROJECT_PATH) -> str:
    """Return the package version declared in client/pyproject.toml."""
    with pyproject_path.open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"]).strip()


def read_client_init_version(init_path: Path = CLIENT_INIT_PATH) -> str:
    """Return __version__ declared in client/src/modsync_client/__init__.py."""
    content = init_path.read_text(encoding="utf-8")
    match = _INIT_VERSION_RE.search(content)
    if match is None:
        raise ValueError(f"Could not find __version__ assignment in {init_path}")
    return match.group(1).strip()


def read_client_lock_version(lock_path: Path = CLIENT_LOCK_PATH) -> str:
    """Return the modsync-client package version recorded in client/uv.lock."""
    with lock_path.open("rb") as handle:
        data = tomllib.load(handle)
    for pkg in data.get("package", []):
        if isinstance(pkg, dict) and pkg.get("name") == CLIENT_PACKAGE_NAME:
            return str(pkg["version"]).strip()
    raise ValueError(f"Package {CLIENT_PACKAGE_NAME!r} not found in {lock_path}")


def paths_require_client_version_bump(paths: list[str]) -> bool:
    """Return True if any changed path affects the shipped ModSync client binary/installer."""
    for path in paths:
        normalized = path.strip()
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if normalized in CLIENT_SHIPPED_FILES or any(
            normalized.startswith(prefix) for prefix in CLIENT_SHIPPED_PREFIXES
        ):
            return True
    return False


def check_client_version(
    ctx: GitHubContext,
    *,
    pyproject_path: Path = CLIENT_PYPROJECT_PATH,
    init_path: Path = CLIENT_INIT_PATH,
    lock_path: Path = CLIENT_LOCK_PATH,
) -> list[str]:
    """Validate client version consistency across files and unreleased bump on shipped changes."""
    errors: list[str] = []
    pyproject_ver = read_client_version(pyproject_path)
    init_ver = read_client_init_version(init_path)
    lock_ver = read_client_lock_version(lock_path)

    if len({pyproject_ver, init_ver, lock_ver}) != 1:
        errors.append(
            "ModSync client version mismatch across files: "
            f"{pyproject_path}={pyproject_ver!r}, "
            f"{init_path}={init_ver!r}, "
            f"{lock_path}={lock_ver!r}. Keep all three synchronized."
        )

    changed = list_changed_files(
        event=ctx.event_name,
        before_sha=ctx.before_sha,
        base_ref=ctx.base_ref,
    )
    if changed and paths_require_client_version_bump(changed):
        tag_name = f"{RELEASE_TAG_PREFIX}{pyproject_ver}"
        if tag_exists(tag_name):
            errors.append(
                f"Shipped ModSync client files changed, but release tag {tag_name!r} already exists. "
                f"Bump the version in {pyproject_path}, {init_path}, and {lock_path}."
            )

    return errors


def resolve_release_plan(
    ctx: GitHubContext,
    *,
    pyproject_path: Path = CLIENT_PYPROJECT_PATH,
) -> ReleasePlan:
    """Determine version, tag, artifact reuse, and whether release build/E2E must run."""
    if ctx.ref.startswith(f"refs/tags/{RELEASE_TAG_PREFIX}"):
        app_version = ctx.ref_name.removeprefix(RELEASE_TAG_PREFIX)
        tag_name = ctx.ref_name
        should_release = True
        is_tag_push = True
    else:
        app_version = read_client_version(pyproject_path)
        tag_name = f"{RELEASE_TAG_PREFIX}{app_version}"
        is_tag_push = False
        if ctx.event_name == "workflow_dispatch":
            should_release = ctx.bool_input("publish_release")
        elif tag_exists(tag_name):
            print(f"Tag {tag_name} already exists; skipping release.")
            should_release = False
        else:
            print(f"New version {app_version} detected on main; will publish {tag_name}.")
            should_release = True

    artifact_run_id = ""
    if should_release and ctx.event_name != "workflow_dispatch" and not is_tag_push:
        artifact_run_id = find_release_run(
            commit_sha=ctx.sha,
            repo=ctx.repository,
            expected_version=app_version,
        )

    needs_build = (not artifact_run_id) and (
        should_release or ctx.event_name == "workflow_dispatch"
    )
    return ReleasePlan(
        app_version=app_version,
        tag_name=tag_name,
        should_release=should_release,
        artifact_run_id=artifact_run_id,
        needs_build=needs_build,
    )
