"""Unit and integration tests for ci/sync_prod/."""

from __future__ import annotations

import contextlib
import http.server
import io
import os
import stat
import subprocess
import sys
import tempfile
import threading
import typing
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci import sync_prod  # noqa: E402


class _RecordingHandler(http.server.BaseHTTPRequestHandler):
    requests_received: typing.ClassVar[list[tuple[str, str | None]]] = []

    def do_POST(self) -> None:
        token = self.headers.get("X-Admin-Token")
        self.requests_received.append((self.path, token))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"reloaded": true}')

    def log_message(self, format: str, *args: object) -> None:
        return


class SyncProdTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.repo = self.root / "repo"
        self.prod = self.root / "prod"
        self.repo.mkdir()
        self.prod.mkdir()

        self.git_env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "Test User",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test User",
            "GIT_COMMITTER_EMAIL": "test@example.com",
        }
        self._git("init", "-b", "main")
        self._seed_repo_commit_v1()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _git(self, *args: str) -> str:
        res = subprocess.run(
            ["git", *args],
            cwd=self.repo,
            env=self.git_env,
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    def _write_repo_file(self, rel_path: str, content: str, executable: bool = False) -> None:
        target = self.repo / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        if executable:
            os.chmod(target, 0o755)

    def _seed_repo_commit_v1(self) -> str:
        self._write_repo_file("pyproject.toml", "[project]\nname = 'test'\n")
        self._write_repo_file("README.md", "# excluded\n")
        self._write_repo_file("docker-compose.dev.yml", "name: dev\n")
        self._write_repo_file("deploy/prod/docker-compose.prod.yml", "name: minecraft-server\n")
        self._write_repo_file("server/Dockerfile", "FROM itzg/minecraft-server:latest\n")
        self._write_repo_file("server/.dockerignore", "**/tests\n")
        self._write_repo_file("server/docker-entrypoint.sh", "#!/bin/bash\nexec /start\n", executable=True)
        self._write_repo_file("server/sync_mods/__init__.py", "from __future__ import annotations\n")
        self._write_repo_file("server/sync_mods/cli.py", "print('sync_mods v1')\n", executable=True)
        self._write_repo_file("server/sync_mods/tests/test_cli.py", "# excluded test\n")
        self._write_repo_file("server/sync_mod_configurations/__init__.py", "from __future__ import annotations\n")
        self._write_repo_file(
            "server/sync_mod_configurations/cli.py", "print('sync_cfg v1')\n", executable=True
        )
        self._write_repo_file("server/sync_mod_configurations/tests/test_cli.py", "# excluded test\n")
        self._write_repo_file("server/mods/_bridge/__init__.py", "from __future__ import annotations\n")
        self._write_repo_file("server/mods/_bridge/tests/test_bridge.py", "# excluded test\n")
        self._write_repo_file("server/mods/paradigm/sync.py", "print('paradigm v1')\n", executable=True)
        self._write_repo_file("server/mods/paradigm/configs/main.json", '{"v": 1}\n')
        self._write_repo_file("server/mods/paradigm/configs/nested/sub.toml", "k = 1\n")
        self._write_repo_file("server/mods/paradigm/AGENTS.md", "# excluded\n")
        self._write_repo_file("server/mods/paradigm/.agents/skills/paradigm-config/SKILL.md", "# excluded\n")
        self._write_repo_file("server/mods/paradigm/test_sync.py", "# excluded\n")
        self._write_repo_file("server/mods/oldmod/sync.py", "print('oldmod')\n")
        self._write_repo_file("server/mods/oldmod/configs/old.toml", "old = true\n")
        self._write_repo_file("modsync_api/Dockerfile", "FROM python:3.12-slim\n")
        self._write_repo_file("modsync_api/.dockerignore", ".venv\n")
        self._write_repo_file("modsync_api/pyproject.toml", "[project]\nname = 'modsync-api'\n")
        self._write_repo_file("modsync_api/uv.lock", "# excluded lock\n")
        self._write_repo_file("modsync_api/app/main.py", "app = 'v1'\n")
        self._write_repo_file("modsync_api/app/routers/health.py", "ok = True\n")
        self._write_repo_file("modsync_api/app/legacy/old_router.py", "legacy = True\n")
        self._write_repo_file("modsync_api/tests/test_api.py", "# excluded test\n")
        for cat in ("server-client", "server-only", "client-only"):
            (self.repo / "deploy" / "dev" / "modpack" / cat).mkdir(parents=True, exist_ok=True)
            (self.repo / "deploy" / "dev" / "modpack" / cat / ".gitkeep").write_text("", encoding="utf-8")

        self._git("add", "-A")
        self._git("commit", "-m", "v1")
        return self._git("rev-parse", "HEAD")

    def _run_cli(self, *args: str, reload_url: str = sync_prod.DEFAULT_RELOAD_URL) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = sync_prod.main(list(args), repo_root=self.repo, reload_url=reload_url)
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_requires_init_when_deployed_commit_missing(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--skip-fetch")
        self.assertEqual(rc, 1)
        self.assertIn("--init", err)

    def test_init_preserves_prestaged_files_and_applies_allowlist(self) -> None:
        (self.prod / "data" / "world").mkdir(parents=True)
        (self.prod / "data" / "world" / "level.dat").write_bytes(b"world-bytes")
        (self.prod / "modpack" / "server-client").mkdir(parents=True)
        (self.prod / "modpack" / "server-client" / "staged.jar").write_bytes(b"jar-bytes")
        (self.prod / ".env").write_text("MODSYNC_ADMIN_TOKEN=prod-secret\n", encoding="utf-8")

        rc, out, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--ref",
            "HEAD",
            "--init",
            "--skip-fetch",
        )
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("Runtime sync", out)

        # Pre-staged state untouched
        self.assertEqual((self.prod / "data" / "world" / "level.dat").read_bytes(), b"world-bytes")
        self.assertEqual((self.prod / "modpack" / "server-client" / "staged.jar").read_bytes(), b"jar-bytes")
        self.assertEqual((self.prod / ".env").read_text(encoding="utf-8"), "MODSYNC_ADMIN_TOKEN=prod-secret\n")

        # .deployed-commit matches HEAD
        head_sha = self._git("rev-parse", "HEAD")
        self.assertEqual((self.prod / ".deployed-commit").read_text(encoding="utf-8"), f"{head_sha}\n")

        # Allowlisted files present
        runtime = self.prod / "runtime"
        self.assertTrue((runtime / "docker-compose.yml").is_file())
        self.assertTrue((runtime / "mc-server" / "Dockerfile").is_file())
        self.assertTrue((runtime / "mc-server" / ".dockerignore").is_file())
        self.assertTrue((runtime / "mc-server" / "docker-entrypoint.sh").is_file())
        self.assertEqual(os.stat(runtime / "mc-server" / "docker-entrypoint.sh").st_mode & 0o777, 0o755)
        self.assertTrue((runtime / "mc-server" / "sync_mods" / "__init__.py").is_file())
        self.assertTrue((runtime / "mc-server" / "sync_mods" / "cli.py").is_file())
        self.assertTrue((runtime / "mc-server" / "sync_mod_configurations" / "__init__.py").is_file())
        self.assertTrue((runtime / "mc-server" / "sync_mod_configurations" / "cli.py").is_file())
        self.assertTrue((runtime / "mc-server" / "mods" / "_bridge" / "__init__.py").is_file())
        self.assertTrue((runtime / "mc-server" / "mods" / "paradigm" / "sync.py").is_file())
        self.assertTrue((runtime / "mc-server" / "mods" / "paradigm" / "configs" / "main.json").is_file())
        self.assertTrue((runtime / "mc-server" / "mods" / "paradigm" / "configs" / "nested" / "sub.toml").is_file())
        self.assertTrue((runtime / "modsync_api" / "Dockerfile").is_file())
        self.assertTrue((runtime / "modsync_api" / ".dockerignore").is_file())
        self.assertTrue((runtime / "modsync_api" / "pyproject.toml").is_file())
        self.assertTrue((runtime / "modsync_api" / "app" / "main.py").is_file())
        self.assertTrue((runtime / "modsync_api" / "app" / "routers" / "health.py").is_file())

        # Excluded files absent
        self.assertFalse((runtime / "README.md").exists())
        self.assertFalse((runtime / "docker-compose.dev.yml").exists())
        self.assertFalse((runtime / "mc-server" / "sync_mods" / "tests").exists())
        self.assertFalse((runtime / "mc-server" / "sync_mod_configurations" / "tests").exists())
        self.assertFalse((runtime / "mc-server" / "mods" / "_bridge" / "tests").exists())
        self.assertFalse((runtime / "mc-server" / "mods" / "paradigm" / "AGENTS.md").exists())
        self.assertFalse((runtime / "mc-server" / "mods" / "paradigm" / ".agents").exists())
        self.assertFalse((runtime / "mc-server" / "mods" / "paradigm" / "test_sync.py").exists())
        self.assertFalse((runtime / "modsync_api" / "uv.lock").exists())
        self.assertFalse((runtime / "modsync_api" / "tests").exists())

        # Subsequent --init must fail
        rc2, _, err2 = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--ref",
            "HEAD",
            "--init",
            "--skip-fetch",
        )
        self.assertEqual(rc2, 1)
        self.assertIn("already exists", err2)

    def test_update_preserves_mods_inode_and_prunes_stale_files_and_subdirs(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--init", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)

        mods_dir = self.prod / "runtime" / "mc-server" / "mods"
        mods_inode_before = os.stat(mods_dir).st_ino

        # Seed a legacy top-level subtree and verify it gets pruned during runtime sync
        legacy_dir = self.prod / "runtime" / "sync_mods"
        legacy_dir.mkdir(parents=True)
        (legacy_dir / "old.py").write_text("# legacy", encoding="utf-8")

        # Remove oldmod, nested config, and modsync_api legacy subdir in commit v2
        (self.repo / "server" / "mods" / "oldmod" / "sync.py").unlink()
        (self.repo / "server" / "mods" / "oldmod" / "configs" / "old.toml").unlink()
        (self.repo / "server" / "mods" / "paradigm" / "configs" / "nested" / "sub.toml").unlink()
        (self.repo / "modsync_api" / "app" / "legacy" / "old_router.py").unlink()
        self._write_repo_file("modsync_api/app/main.py", "app = 'v2'\n")
        self._git("add", "-A")
        self._git("commit", "-m", "v2")

        rc, out, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("1 updated", out)

        self.assertEqual(os.stat(mods_dir).st_ino, mods_inode_before)
        self.assertFalse((mods_dir / "oldmod").exists())
        self.assertFalse((mods_dir / "paradigm" / "configs" / "nested").exists())
        self.assertFalse(legacy_dir.exists())
        self.assertFalse((self.prod / "runtime" / "modsync_api" / "app" / "legacy").exists())
        self.assertEqual((self.prod / "runtime" / "modsync_api" / "app" / "main.py").read_text(), "app = 'v2'\n")

    def test_source_local_stages_working_tree_without_deployed_commit(self) -> None:
        self._write_repo_file("modsync_api/app/main.py", "app = 'local-uncommitted'\n")
        rc, out, err = self._run_cli("--prod-dir", str(self.prod), "--source", "local")
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("Runtime sync (local)", out)
        self.assertEqual(
            (self.prod / "runtime" / "modsync_api" / "app" / "main.py").read_text(),
            "app = 'local-uncommitted'\n",
        )
        self.assertTrue((self.prod / "runtime" / "mc-server" / "Dockerfile").is_file())
        self.assertFalse((self.prod / ".deployed-commit").exists())

    def test_dry_run_makes_zero_modifications(self) -> None:
        rc, out, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--ref",
            "HEAD",
            "--init",
            "--skip-fetch",
            "--dry-run",
        )
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("[DRY-RUN]", out)
        self.assertFalse((self.prod / ".deployed-commit").exists())
        self.assertFalse((self.prod / "runtime").exists())

        # Initialize for real, then verify --promote-mods --dry-run leaves modpack untouched
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--init", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)
        (self.repo / "deploy" / "dev" / "modpack" / "client-only" / "iris.jar").write_bytes(b"iris-v1")

        rc, out, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--promote-mods",
            "--dry-run",
        )
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("[DRY-RUN]", out)
        self.assertFalse((self.prod / "modpack").exists())

    def test_promote_mods_permissions_pruning_and_gitkeep(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--init", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)

        (self.prod / "modpack" / "server-client").mkdir(parents=True, exist_ok=True)
        (self.prod / "modpack" / "server-client" / ".gitkeep").write_text("", encoding="utf-8")
        (self.prod / "modpack" / "server-client" / "stale.jar").write_bytes(b"stale")
        (self.repo / "deploy" / "dev" / "modpack" / "server-client" / "create.jar").write_bytes(b"create-v1")
        (self.repo / "deploy" / "dev" / "modpack" / "client-only" / "jade.jar").write_bytes(b"jade-v1")
        os.chmod(self.repo / "deploy" / "dev" / "modpack" / "server-client" / "create.jar", 0o600)

        rc, out, err = self._run_cli("--prod-dir", str(self.prod), "--promote-mods")
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("2 added/updated, 1 removed", out)
        self.assertIn("make prod-update", err)
        self.assertIn("sync_mods_drive.py --env prod", out)

        self.assertTrue((self.prod / "modpack" / "server-client" / ".gitkeep").is_file())
        self.assertFalse((self.prod / "modpack" / "server-client" / "stale.jar").exists())

        # Verify directory 0o755 and jar 0o644 permissions
        self.assertEqual(stat.S_IMODE((self.prod / "modpack").stat().st_mode), 0o755)
        for cat in ("server-client", "server-only", "client-only"):
            self.assertEqual(stat.S_IMODE((self.prod / "modpack" / cat).stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((self.prod / "modpack" / "server-client" / "create.jar").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE((self.prod / "modpack" / "client-only" / "jade.jar").stat().st_mode), 0o644)

    def test_promote_mods_reload_guards_by_category(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--init", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)
        (self.prod / ".env").write_text("MODSYNC_ADMIN_TOKEN=\"secret-admin-tok\"\n", encoding="utf-8")

        _RecordingHandler.requests_received = []
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _RecordingHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            reload_url = f"http://127.0.0.1:{server.server_port}/api/reload"

            # 1. Server mod change with --reload must fail and NOT POST /api/reload
            (self.repo / "deploy" / "dev" / "modpack" / "server-only" / "spark.jar").write_bytes(b"spark-v1")
            rc, _, err = self._run_cli(
                "--prod-dir",
                str(self.prod),
                "--promote-mods",
                "--categories",
                "server-only",
                "--reload",
                reload_url=reload_url,
            )
            self.assertEqual(rc, 1)
            self.assertIn("Refusing --reload", err)
            self.assertEqual(_RecordingHandler.requests_received, [])

            # 2. Client-only mod change with --reload succeeds and sends X-Admin-Token
            (self.repo / "deploy" / "dev" / "modpack" / "client-only" / "oculus.jar").write_bytes(b"oculus-v1")
            rc, out, err = self._run_cli(
                "--prod-dir",
                str(self.prod),
                "--promote-mods",
                "--categories",
                "client-only",
                "--reload",
                reload_url=reload_url,
            )
            self.assertEqual(rc, 0, msg=err)
            self.assertIn("Reloaded modsync-api", out)
            self.assertEqual(_RecordingHandler.requests_received, [("/api/reload", "secret-admin-tok")])
        finally:
            server.shutdown()
            server.server_close()

    def test_promote_mods_supports_source_modpack_dir_override_and_rejects_missing_source(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod), "--ref", "HEAD", "--init", "--skip-fetch")
        self.assertEqual(rc, 0, msg=err)

        missing_src = self.root / "missing-modpack"
        rc, _, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--promote-mods",
            "--source-modpack-dir",
            str(missing_src),
        )
        self.assertEqual(rc, 1)
        self.assertIn("Source modpack directory does not exist", err)

        alt_src = self.root / "alt-modpack"
        (alt_src / "client-only").mkdir(parents=True)
        (alt_src / "client-only" / "sodium.jar").write_bytes(b"sodium-v1")
        rc, out, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--promote-mods",
            "--source-modpack-dir",
            str(alt_src),
        )
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("1 added/updated", out)
        self.assertTrue((self.prod / "modpack" / "client-only" / "sodium.jar").is_file())


if __name__ == "__main__":
    unittest.main()
