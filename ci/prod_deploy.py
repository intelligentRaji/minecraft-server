"""Production deployment plan resolution for origin/main."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import PurePosixPath

from .github_env import GitHubContext
from .modpack_lock import DEFAULT_LOCK_FILENAME, SERVER_CATEGORIES, diff_lock_categories, parse_lock_bytes
from .path_triggers import list_changed_files

EXCLUDED_PATH_PARTS: frozenset[str] = frozenset({"__pycache__", ".venv", ".agents", "tests", ".git"})
SERVER_IMAGE_ROOT_FILES: frozenset[str] = frozenset({"Dockerfile", ".dockerignore", "docker-entrypoint.sh"})
ZERO_SHA = "0" * 40


@dataclass(frozen=True)
class ProdDeployPlan:
    """Resolved deployment actions for a main push or manual dispatch."""

    should_deploy: bool
    restart_mc: bool
    rebuild_modsync_api: bool
    dry_run: bool
    changed_runtime_paths: tuple[str, ...]
    reason: str
    sync_modpack: bool = False
    reload_modsync_api: bool = False

    def to_outputs(self) -> dict[str, str]:
        """Serialize plan fields as GitHub Actions step outputs."""
        return {
            "should_deploy": "true" if self.should_deploy else "false",
            "restart_mc": "true" if self.restart_mc else "false",
            "rebuild_modsync_api": "true" if self.rebuild_modsync_api else "false",
            "sync_modpack": "true" if self.sync_modpack else "false",
            "reload_modsync_api": "true" if self.reload_modsync_api else "false",
            "dry_run": "true" if self.dry_run else "false",
            "changed_count": str(len(self.changed_runtime_paths)),
            "reason": self.reason,
        }


def _classify_runtime_target(rel_path: PurePosixPath) -> str | None:
    """Return 'compose', 'lockfile', 'mc', 'modsync_api', or None for non-runtime paths."""
    parts = rel_path.parts
    if not parts or ".." in parts or rel_path.is_absolute():
        return None
    if any(part in EXCLUDED_PATH_PARTS for part in parts):
        return None

    if rel_path == PurePosixPath("docker-compose.yml"):
        return "compose"
    if rel_path == PurePosixPath(DEFAULT_LOCK_FILENAME):
        return "lockfile"

    if len(parts) == 2 and parts[0] == "server" and parts[1] in SERVER_IMAGE_ROOT_FILES:
        return "mc"
    if len(parts) == 3 and parts[:2] in (("server", "sync_mods"), ("server", "sync_mod_configurations")):
        return "mc" if parts[2].endswith(".py") else None
    if len(parts) == 4 and parts[:3] == ("server", "mods", "_bridge") and parts[3].endswith(".py"):
        return "mc"
    if (
        len(parts) >= 4
        and parts[0] == "server"
        and parts[1] == "mods"
        and parts[2] not in ("_bridge", "__pycache__")
        and not parts[2].startswith(".")
    ):
        if len(parts) == 4 and parts[3] == "sync.py":
            return "mc"
        if parts[3] == "configs" and len(parts) >= 5:
            return "mc"
        return None

    if len(parts) >= 2 and parts[0] == "modsync_api":
        if len(parts) == 2 and parts[1] in ("Dockerfile", ".dockerignore", "pyproject.toml"):
            return "modsync_api"
        if len(parts) >= 3 and parts[1] == "app" and rel_path.suffix not in (".pyc", ".pyo"):
            return "modsync_api"
        return None

    return None


def _git_show_bytes(ref: str, rel_path: str) -> bytes | None:
    proc = subprocess.run(
        ["git", "show", f"{ref}:{rel_path}"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout


def diff_git_lock_categories(before_sha: str, head_ref: str = "HEAD") -> set[str] | None:
    """Compare old vs new modpack.lock.json across git refs, returning changed categories or None."""
    if not before_sha or before_sha == ZERO_SHA:
        return None

    new_bytes = _git_show_bytes(head_ref, DEFAULT_LOCK_FILENAME)
    if new_bytes is None:
        return None

    try:
        new_lock = parse_lock_bytes(new_bytes)
        old_bytes = _git_show_bytes(before_sha, DEFAULT_LOCK_FILENAME)
        old_lock = parse_lock_bytes(old_bytes) if old_bytes is not None else None
    except ValueError:
        return None

    return diff_lock_categories(old_lock, new_lock)


def classify_prod_paths(
    paths: list[str] | None,
    *,
    changed_lock_categories: set[str] | None = None,
) -> ProdDeployPlan:
    """Classify changed repository paths into production image/modpack/deploy requirements."""
    if paths is None:
        return ProdDeployPlan(
            should_deploy=True,
            restart_mc=True,
            rebuild_modsync_api=True,
            dry_run=False,
            changed_runtime_paths=(),
            reason="git diff unavailable; full sync and recreate required",
            sync_modpack=True,
            reload_modsync_api=True,
        )

    matched: list[str] = []
    seen: set[str] = set()
    restart_mc = False
    rebuild_modsync_api = False
    sync_modpack = False
    reload_modsync_api = False

    for raw_path in paths:
        normalized = raw_path.strip()
        while normalized.startswith("./"):
            normalized = normalized[2:]
        if not normalized or normalized in seen:
            continue

        target = _classify_runtime_target(PurePosixPath(normalized))
        if target is None:
            continue

        seen.add(normalized)
        matched.append(normalized)
        if target == "compose":
            restart_mc = True
            rebuild_modsync_api = True
        elif target == "modsync_api":
            rebuild_modsync_api = True
        elif target == "lockfile":
            sync_modpack = True
            if changed_lock_categories is None or (changed_lock_categories & SERVER_CATEGORIES):
                restart_mc = True
            if changed_lock_categories is None or "client-only" in changed_lock_categories:
                reload_modsync_api = True
        else:
            restart_mc = True

    if restart_mc:
        reload_modsync_api = False

    if not matched:
        return ProdDeployPlan(
            should_deploy=False,
            restart_mc=False,
            rebuild_modsync_api=False,
            dry_run=False,
            changed_runtime_paths=(),
            reason="no production runtime files changed",
        )

    return ProdDeployPlan(
        should_deploy=True,
        restart_mc=restart_mc,
        rebuild_modsync_api=rebuild_modsync_api,
        dry_run=False,
        changed_runtime_paths=tuple(matched),
        reason=f"{len(matched)} production runtime path(s) changed",
        sync_modpack=sync_modpack,
        reload_modsync_api=reload_modsync_api,
    )


def resolve_prod_deploy_plan(ctx: GitHubContext) -> ProdDeployPlan:
    """Resolve the production deploy plan from the current GitHub Actions context."""
    if ctx.event_name == "workflow_dispatch":
        dry_run = ctx.bool_input("dry_run")
        restart_mc = ctx.bool_input("force_restart_mc")
        rebuild_modsync_api = ctx.bool_input("force_rebuild_modsync_api")
        sync_modpack = ctx.bool_input("force_sync_modpack")
        return ProdDeployPlan(
            should_deploy=True,
            restart_mc=restart_mc,
            rebuild_modsync_api=rebuild_modsync_api,
            dry_run=dry_run,
            changed_runtime_paths=(),
            reason="manual workflow_dispatch",
            sync_modpack=sync_modpack,
            reload_modsync_api=sync_modpack and not restart_mc,
        )

    if ctx.event_name == "push":
        if ctx.ref and ctx.ref != "refs/heads/main":
            return ProdDeployPlan(
                should_deploy=False,
                restart_mc=False,
                rebuild_modsync_api=False,
                dry_run=False,
                changed_runtime_paths=(),
                reason=f"ignoring non-main ref {ctx.ref}",
            )
        changed = list_changed_files(
            event="push",
            before_sha=ctx.before_sha,
            head_ref="HEAD",
        )
        lock_categories: set[str] | None = None
        if changed is not None and DEFAULT_LOCK_FILENAME in {p.lstrip("./") for p in changed}:
            lock_categories = diff_git_lock_categories(ctx.before_sha, head_ref="HEAD")
        return classify_prod_paths(changed, changed_lock_categories=lock_categories)

    return ProdDeployPlan(
        should_deploy=False,
        restart_mc=False,
        rebuild_modsync_api=False,
        dry_run=False,
        changed_runtime_paths=(),
        reason=f"unsupported event {ctx.event_name or 'unknown'}",
    )
