"""Production host deploy executor invoked by deploy-prod.yml."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from .modpack_lock import DEFAULT_LOCK_FILENAME, load_lockfile, sync_modpack_from_lock
from .sync_prod.reload import trigger_prod_reload

CommandRunner = Callable[[list[str], bool], subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class ProdDeployConfig:
    """Resolved paths and action flags for executing a production deploy."""

    prod_dir: Path
    assets_dir: Path
    lock_file: Path
    restart_mc: bool
    rebuild_modsync_api: bool
    sync_modpack: bool
    reload_modsync_api: bool
    dry_run: bool
    reason: str


def _default_run(cmd: list[str], check: bool) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, check=check)


def _env_flag(env: Mapping[str, str], name: str) -> bool:
    return env.get(name, "").strip().lower() == "true"


def load_prod_deploy_config(
    env: Mapping[str, str] | None = None,
    *,
    repo_root: Path | None = None,
) -> ProdDeployConfig:
    """Resolve production deploy paths and plan flags from environment variables."""
    source_env = os.environ if env is None else env
    root = Path.cwd() if repo_root is None else repo_root

    prod_raw = source_env.get("VAR_MC_PROD_DIR", "").strip() or source_env.get("MC_PROD_DIR", "").strip()
    if not prod_raw:
        raise RuntimeError(
            "MC_PROD_DIR is not set. Configure vars.MC_PROD_DIR or set MC_PROD_DIR on the self-hosted runner."
        )

    assets_raw = source_env.get("VAR_MC_ASSETS_DIR", "").strip() or source_env.get("MC_ASSETS_DIR", "").strip()
    assets_dir = (Path(assets_raw) / "mods") if assets_raw else (root / "assets" / "mods")

    return ProdDeployConfig(
        prod_dir=Path(prod_raw),
        assets_dir=assets_dir,
        lock_file=root / DEFAULT_LOCK_FILENAME,
        restart_mc=_env_flag(source_env, "RESTART_MC"),
        rebuild_modsync_api=_env_flag(source_env, "REBUILD_MODSYNC_API"),
        sync_modpack=_env_flag(source_env, "SYNC_MODPACK"),
        reload_modsync_api=_env_flag(source_env, "RELOAD_MODSYNC_API"),
        dry_run=_env_flag(source_env, "DRY_RUN"),
        reason=source_env.get("PLAN_REASON", "").strip() or "unspecified",
    )


def _inspect_container(name: str, fmt: str, runner: CommandRunner) -> str:
    proc = runner(["docker", "inspect", "-f", fmt, name], False)
    if proc.returncode != 0:
        return ""
    return proc.stdout.strip()


def execute_prod_deploy(
    config: ProdDeployConfig,
    *,
    runner: CommandRunner = _default_run,
    reload_fn: Callable[[Path], str] = trigger_prod_reload,
) -> None:
    """Execute production modpack sync, WireGuard health gate, container updates, and API reload."""
    compose_file = config.prod_dir / "docker-compose.yml"
    env_file = config.prod_dir / ".env"
    if not compose_file.is_file():
        raise RuntimeError(f"{compose_file} is missing.")
    if not env_file.is_file():
        raise RuntimeError(f"{env_file} is missing.")

    print(
        "Deploy plan: "
        f"reason={config.reason} "
        f"restart_mc={str(config.restart_mc).lower()} "
        f"rebuild_modsync_api={str(config.rebuild_modsync_api).lower()} "
        f"sync_modpack={str(config.sync_modpack).lower()} "
        f"reload_api={str(config.reload_modsync_api).lower()} "
        f"dry_run={str(config.dry_run).lower()}"
    )

    prod_modpack_dir = config.prod_dir / "modpack"
    if config.dry_run:
        if config.sync_modpack and config.lock_file.is_file():
            lock = load_lockfile(config.lock_file)
            sync_modpack_from_lock(lock, prod_modpack_dir, config.assets_dir, dry_run=True)
        print(
            f"[DRY-RUN] Would update {compose_file} services "
            f"(mc={str(config.restart_mc).lower()}, "
            f"modsync-api={str(config.rebuild_modsync_api).lower()}, "
            f"reload={str(config.reload_modsync_api).lower()})."
        )
        return

    wg_status = _inspect_container("mc-wireguard-tunnel", "{{.State.Health.Status}}", runner)
    if wg_status != "healthy":
        raise RuntimeError(f"mc-wireguard-tunnel is not healthy (status: {wg_status or 'missing'}).")

    compose_base = ["docker", "compose", "-f", str(compose_file), "--env-file", str(env_file)]

    if config.restart_mc:
        mc_running = _inspect_container("mc-forge-server", "{{.State.Running}}", runner)
        if mc_running == "true":
            runner([*compose_base, "exec", "-T", "mc", "rcon-cli", "save-all"], False)
        runner([*compose_base, "stop", "mc"], False)

    if config.sync_modpack:
        lock = load_lockfile(config.lock_file)
        sync_modpack_from_lock(lock, prod_modpack_dir, config.assets_dir, dry_run=False)

    if config.restart_mc and config.rebuild_modsync_api:
        runner([*compose_base, "pull"], True)
        runner([*compose_base, "up", "-d", "--force-recreate"], True)
    elif config.restart_mc:
        runner([*compose_base, "pull", "mc"], True)
        runner([*compose_base, "up", "-d", "--force-recreate", "mc"], True)
    elif config.rebuild_modsync_api:
        runner([*compose_base, "pull", "modsync-api"], True)
        runner([*compose_base, "up", "-d", "--no-deps", "--force-recreate", "modsync-api"], True)

    if config.reload_modsync_api and not config.restart_mc:
        resp_body = reload_fn(config.prod_dir)
        print(f"Reloaded modsync-api: {resp_body or 'ok'}")
