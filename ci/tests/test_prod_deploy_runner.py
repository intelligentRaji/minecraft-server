"""Unit tests for ci/prod_deploy_runner.py."""

from __future__ import annotations

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci import modpack_lock  # noqa: E402
from ci.prod_deploy_runner import ProdDeployConfig, execute_prod_deploy, load_prod_deploy_config  # noqa: E402


class ProdDeployRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.prod_dir = self.root / "deploy" / "prod"
        self.assets_dir = self.root / "assets"
        self.prod_dir.mkdir(parents=True)
        (self.prod_dir / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
        (self.prod_dir / ".env").write_text("MODSYNC_ADMIN_TOKEN=secret\n", encoding="utf-8")
        for cat in modpack_lock.ALL_CATEGORIES:
            (self.assets_dir / cat).mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_lock(self, *, category: str, filename: str, payload: bytes) -> Path:
        (self.assets_dir / category / filename).write_bytes(payload)
        lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    {
                        "category": category,
                        "filename": filename,
                        "sha256": hashlib.sha256(payload).hexdigest(),
                        "size": len(payload),
                    }
                ],
            }
        )
        lock_file = self.root / "modpack.lock.json"
        lock_file.write_text(modpack_lock.dump_lockfile(lock), encoding="utf-8")
        return lock_file

    def test_load_config_requires_prod_dir(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "MC_PROD_DIR is not set"):
            load_prod_deploy_config({}, repo_root=self.root)

    def test_load_config_resolves_assets_mods_subdir(self) -> None:
        cfg = load_prod_deploy_config(
            {
                "VAR_MC_PROD_DIR": str(self.prod_dir),
                "VAR_MC_ASSETS_DIR": str(self.root / "assets"),
            },
            repo_root=self.root,
        )
        self.assertEqual(cfg.assets_dir, self.root / "assets" / "mods")

    def test_dry_run_skips_docker_and_sync_writes(self) -> None:
        lock_file = self._write_lock(category="client-only", filename="iris.jar", payload=b"iris")
        commands: list[list[str]] = []

        def fake_run(cmd: list[str], check: bool) -> subprocess.CompletedProcess[str]:
            commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        cfg = ProdDeployConfig(
            prod_dir=self.prod_dir,
            assets_dir=self.assets_dir,
            lock_file=lock_file,
            restart_mc=True,
            rebuild_modsync_api=False,
            sync_modpack=True,
            reload_modsync_api=False,
            dry_run=True,
            reason="test",
        )
        execute_prod_deploy(cfg, runner=fake_run)
        self.assertEqual(commands, [])
        self.assertFalse((self.prod_dir / "modpack" / "client-only" / "iris.jar").exists())

    def test_unhealthy_wireguard_aborts_before_compose(self) -> None:
        commands: list[list[str]] = []

        def fake_run(cmd: list[str], check: bool) -> subprocess.CompletedProcess[str]:
            commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "starting\n", "")

        cfg = ProdDeployConfig(
            prod_dir=self.prod_dir,
            assets_dir=self.assets_dir,
            lock_file=self.root / "modpack.lock.json",
            restart_mc=True,
            rebuild_modsync_api=False,
            sync_modpack=False,
            reload_modsync_api=False,
            dry_run=False,
            reason="test",
        )
        with self.assertRaisesRegex(RuntimeError, "mc-wireguard-tunnel is not healthy"):
            execute_prod_deploy(cfg, runner=fake_run)
        self.assertEqual(len(commands), 1)

    def test_restart_mc_with_sync_modpack_runs_save_stop_copy_pull_and_recreate(self) -> None:
        lock_file = self._write_lock(category="server-client", filename="create.jar", payload=b"create")
        commands: list[list[str]] = []

        def fake_run(cmd: list[str], check: bool) -> subprocess.CompletedProcess[str]:
            commands.append(cmd)
            if cmd[:3] == ["docker", "inspect", "-f"] and cmd[-1] == "mc-wireguard-tunnel":
                return subprocess.CompletedProcess(cmd, 0, "healthy\n", "")
            if cmd[:3] == ["docker", "inspect", "-f"] and cmd[-1] == "mc-forge-server":
                return subprocess.CompletedProcess(cmd, 0, "true\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        cfg = ProdDeployConfig(
            prod_dir=self.prod_dir,
            assets_dir=self.assets_dir,
            lock_file=lock_file,
            restart_mc=True,
            rebuild_modsync_api=False,
            sync_modpack=True,
            reload_modsync_api=False,
            dry_run=False,
            reason="test",
        )
        reloaded: list[Path] = []
        execute_prod_deploy(cfg, runner=fake_run, reload_fn=lambda p: reloaded.append(p) or "ok")

        self.assertEqual(reloaded, [])
        self.assertEqual((self.prod_dir / "modpack" / "server-client" / "create.jar").read_bytes(), b"create")
        compose_actions = [cmd[6:] for cmd in commands if cmd[:2] == ["docker", "compose"]]
        self.assertEqual(
            compose_actions,
            [
                ["exec", "-T", "mc", "rcon-cli", "save-all"],
                ["stop", "mc"],
                ["pull", "mc"],
                ["up", "-d", "--force-recreate", "mc"],
            ],
        )

    def test_client_only_sync_and_reload_without_restarting_mc(self) -> None:
        lock_file = self._write_lock(category="client-only", filename="iris.jar", payload=b"iris")
        commands: list[list[str]] = []

        def fake_run(cmd: list[str], check: bool) -> subprocess.CompletedProcess[str]:
            commands.append(cmd)
            if cmd[:3] == ["docker", "inspect", "-f"] and cmd[-1] == "mc-wireguard-tunnel":
                return subprocess.CompletedProcess(cmd, 0, "healthy\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        cfg = ProdDeployConfig(
            prod_dir=self.prod_dir,
            assets_dir=self.assets_dir,
            lock_file=lock_file,
            restart_mc=False,
            rebuild_modsync_api=True,
            sync_modpack=True,
            reload_modsync_api=True,
            dry_run=False,
            reason="test",
        )
        reloaded: list[Path] = []
        execute_prod_deploy(cfg, runner=fake_run, reload_fn=lambda p: reloaded.append(p) or "ok")

        self.assertEqual(reloaded, [self.prod_dir])
        compose_actions = [cmd[6:] for cmd in commands if cmd[:2] == ["docker", "compose"]]
        self.assertEqual(
            compose_actions,
            [
                ["pull", "modsync-api"],
                ["up", "-d", "--no-deps", "--force-recreate", "modsync-api"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
