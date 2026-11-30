"""Production deployment plan resolution for origin/main."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from .github_env import GitHubContext
from .path_triggers import list_changed_files

EXCLUDED_PATH_PARTS: frozenset[str] = frozenset({"__pycache__", ".venv", ".agents", "tests", ".git"})
SERVER_IMAGE_ROOT_FILES: frozenset[str] = frozenset({"Dockerfile", ".dockerignore", "docker-entrypoint.sh"})


@dataclass(frozen=True)
class ProdDeployPlan:
    """Resolved deployment actions for a main push or manual dispatch."""

    should_deploy: bool
    restart_mc: bool
    rebuild_modsync_api: bool
    dry_run: bool
    changed_runtime_paths: tuple[str, ...]
    reason: str

    def to_outputs(self) -> dict[str, str]:
        """Serialize plan fields as GitHub Actions step outputs."""
        return {
            "should_deploy": "true" if self.should_deploy else "false",
            "restart_mc": "true" if self.restart_mc else "false",
            "rebuild_modsync_api": "true" if self.rebuild_modsync_api else "false",
            "dry_run": "true" if self.dry_run else "false",
            "changed_count": str(len(self.changed_runtime_paths)),
            "reason": self.reason,
        }


def _classify_runtime_target(rel_path: PurePosixPath) -> str | None:
    """Return 'compose', 'mc', 'modsync_api', or None for non-runtime paths."""
    parts = rel_path.parts
    if not parts or ".." in parts or rel_path.is_absolute():
        return None
    if any(part in EXCLUDED_PATH_PARTS for part in parts):
        return None

    if rel_path == PurePosixPath("docker-compose.yml"):
        return "compose"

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


def classify_prod_paths(paths: list[str] | None) -> ProdDeployPlan:
    """Classify changed repository paths into production image/deploy requirements."""
    if paths is None:
        return ProdDeployPlan(
            should_deploy=True,
            restart_mc=True,
            rebuild_modsync_api=True,
            dry_run=False,
            changed_runtime_paths=(),
            reason="git diff unavailable; full sync and recreate required",
        )

    matched: list[str] = []
    seen: set[str] = set()
    restart_mc = False
    rebuild_modsync_api = False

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
        else:
            restart_mc = True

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
    )


def resolve_prod_deploy_plan(ctx: GitHubContext) -> ProdDeployPlan:
    """Resolve the production deploy plan from the current GitHub Actions context."""
    if ctx.event_name == "workflow_dispatch":
        dry_run = ctx.bool_input("dry_run")
        restart_mc = ctx.bool_input("force_restart_mc")
        rebuild_modsync_api = ctx.bool_input("force_rebuild_modsync_api")
        return ProdDeployPlan(
            should_deploy=True,
            restart_mc=restart_mc,
            rebuild_modsync_api=rebuild_modsync_api,
            dry_run=dry_run,
            changed_runtime_paths=(),
            reason="manual workflow_dispatch",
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
        return classify_prod_paths(changed)

    return ProdDeployPlan(
        should_deploy=False,
        restart_mc=False,
        rebuild_modsync_api=False,
        dry_run=False,
        changed_runtime_paths=(),
        reason=f"unsupported event {ctx.event_name or 'unknown'}",
    )
