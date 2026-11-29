"""Production deployment plan resolution for origin/main."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath

from .github_env import GitHubContext
from .path_triggers import list_changed_files
from .sync_prod import map_allowlist_path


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


def classify_prod_paths(paths: list[str] | None) -> ProdDeployPlan:
    """Classify changed repository paths into production sync/restart requirements."""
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

        mapped = map_allowlist_path(PurePosixPath(normalized))
        if mapped is None:
            continue

        seen.add(normalized)
        matched.append(normalized)
        mapped_str = mapped.as_posix()

        if mapped_str == "docker-compose.yml":
            restart_mc = True
            rebuild_modsync_api = True
        elif mapped_str == "modsync_api" or mapped_str.startswith("modsync_api/"):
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
