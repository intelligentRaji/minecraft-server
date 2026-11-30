"""Unit and integration tests for ci/sync_prod/."""

from __future__ import annotations

import contextlib
import http.server
import io
import os
import stat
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
        for cat in ("server-client", "server-only", "client-only"):
            (self.repo / "deploy" / "dev" / "modpack" / cat).mkdir(parents=True, exist_ok=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _run_cli(self, *args: str, reload_url: str = sync_prod.DEFAULT_RELOAD_URL) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = sync_prod.main(list(args), repo_root=self.repo, reload_url=reload_url)
        return rc, stdout.getvalue(), stderr.getvalue()

    def test_requires_action_and_rejects_categories_without_promote(self) -> None:
        rc, _, err = self._run_cli("--prod-dir", str(self.prod))
        self.assertEqual(rc, 1)
        self.assertIn("--promote-mods or --reload", err)

        rc2, _, err2 = self._run_cli("--prod-dir", str(self.prod), "--categories", "client-only")
        self.assertEqual(rc2, 1)
        self.assertIn("--categories", err2)

    def test_dry_run_makes_zero_modifications(self) -> None:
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

        self.assertEqual(stat.S_IMODE((self.prod / "modpack").stat().st_mode), 0o755)
        for cat in ("server-client", "server-only", "client-only"):
            self.assertEqual(stat.S_IMODE((self.prod / "modpack" / cat).stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE((self.prod / "modpack" / "server-client" / "create.jar").stat().st_mode), 0o644)
        self.assertEqual(stat.S_IMODE((self.prod / "modpack" / "client-only" / "jade.jar").stat().st_mode), 0o644)

    def test_promote_mods_reload_guards_by_category(self) -> None:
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
        missing_src = self.root / "missing-modpack"
        rc, _, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--promote-mods",
            "--source-modpack-dir",
            str(missing_src),
        )
        self.assertEqual(rc, 1)
        self.assertIn("does not exist", err)

        custom_src = self.root / "custom-modpack"
        (custom_src / "client-only").mkdir(parents=True)
        (custom_src / "client-only" / "zoom.jar").write_bytes(b"zoom-v1")

        rc, out, err = self._run_cli(
            "--prod-dir",
            str(self.prod),
            "--promote-mods",
            "--source-modpack-dir",
            str(custom_src),
        )
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("1 added/updated, 0 removed", out)
        self.assertEqual((self.prod / "modpack" / "client-only" / "zoom.jar").read_bytes(), b"zoom-v1")


if __name__ == "__main__":
    unittest.main()
