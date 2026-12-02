"""Unit tests for `sync_mods/cli.py` and `python3 -m sync_mods` entrypoint."""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from collections.abc import Generator
from pathlib import Path
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mods import api_client, cli  # noqa: E402


class SyncModsCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_dir = self.root / "data"
        self.data_mods_dir = self.data_dir / "mods"
        self.data_mods_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @contextlib.contextmanager
    def _stub_modsync_server(
        self,
        *,
        manifest_status: int = 200,
    ) -> Generator[tuple[str, list[tuple[str, str | None]], bytes]]:
        create_bytes = b"create-api-payload"
        requests_seen: list[tuple[str, str | None]] = []
        manifest_payload = {
            "schema_version": 1,
            "version": "srv-v1",
            "mods": [
                {
                    "filename": "create.jar",
                    "category": "server-client",
                    "sha256": hashlib.sha256(create_bytes).hexdigest(),
                    "size": len(create_bytes),
                    "url": "/api/admin/mods/server-client/create.jar",
                }
            ],
        }

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                token = self.headers.get("X-Admin-Token")
                requests_seen.append((self.path, token))
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    return
                if token != "admin-secret":
                    self.send_response(401)
                    self.end_headers()
                    return
                if self.path == "/api/admin/server-manifest":
                    self.send_response(manifest_status)
                    self.end_headers()
                    if manifest_status == 200:
                        self.wfile.write(json.dumps(manifest_payload).encode("utf-8"))
                    return
                if self.path == "/api/admin/mods/server-client/create.jar":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(create_bytes)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                token = self.headers.get("X-Admin-Token")
                requests_seen.append((f"POST:{self.path}", token))
                self.send_response(200 if token == "admin-secret" else 401)
                self.end_headers()
                if token == "admin-secret":
                    self.wfile.write(b'{"changed":false,"version":"abc","notified_clients":1}')

            def log_message(self, format: str, *args: object) -> None:
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests_seen, create_bytes
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()

    def test_parse_args_defaults_and_flags(self) -> None:
        args = cli.parse_args(["--dry-run", "--data-dir", "/srv/mc", "--modsync-url", "http://127.0.0.1:9000"])
        self.assertTrue(args.dry_run)
        self.assertEqual(args.data_dir, "/srv/mc")
        self.assertEqual(args.modsync_url, "http://127.0.0.1:9000")

    def test_main_aborts_before_touching_data_mods_when_api_unhealthy(self) -> None:
        (self.data_mods_dir / "existing.jar").write_bytes(b"old-mod")
        with (
            patch.dict("os.environ", {"MC_DATA_DIR": str(self.data_dir), "MODSYNC_ADMIN_TOKEN": "admin-secret"}),
            patch.object(api_client, "check_modsync_health", side_effect=OSError("connection refused")),
        ):
            rc = cli.main(["--modsync-url", "http://modsync-api:8080"])

        self.assertEqual(rc, 1)
        self.assertEqual([p.name for p in self.data_mods_dir.iterdir()], ["existing.jar"])

    def test_main_syncs_prunes_and_notifies_reload(self) -> None:
        (self.data_mods_dir / "stale.jar").write_bytes(b"stale")
        with (
            self._stub_modsync_server() as (base_url, requests_seen, create_bytes),
            patch.dict("os.environ", {"MODSYNC_ADMIN_TOKEN": "admin-secret"}),
        ):
            rc = cli.main(["--data-dir", str(self.data_dir), "--modsync-url", base_url])

        self.assertEqual(rc, 0)
        self.assertEqual([p.name for p in self.data_mods_dir.iterdir()], ["create.jar"])
        self.assertEqual((self.data_mods_dir / "create.jar").read_bytes(), create_bytes)
        self.assertEqual(
            requests_seen,
            [
                ("/health", None),
                ("/api/admin/server-manifest", "admin-secret"),
                ("/api/admin/mods/server-client/create.jar", "admin-secret"),
                ("POST:/api/reload", "admin-secret"),
            ],
        )

    def test_main_fails_without_admin_token_or_on_http_error(self) -> None:
        with (
            self._stub_modsync_server() as (base_url, _, _),
            patch.dict("os.environ", {"MC_DATA_DIR": str(self.data_dir)}, clear=True),
        ):
            self.assertEqual(cli.main(["--modsync-url", base_url]), 1)

        with (
            self._stub_modsync_server(manifest_status=401) as (base_url, _, _),
            patch.dict("os.environ", {"MODSYNC_ADMIN_TOKEN": "admin-secret"}),
        ):
            self.assertEqual(cli.main(["--data-dir", str(self.data_dir), "--modsync-url", base_url]), 1)

    def test_main_dry_run_and_module_entrypoint(self) -> None:
        with (
            self._stub_modsync_server() as (base_url, requests_seen, _),
            patch.dict("os.environ", {"MODSYNC_ADMIN_TOKEN": "admin-secret"}),
        ):
            rc = cli.main(["--dry-run", "--data-dir", str(self.data_dir), "--modsync-url", base_url])

        self.assertEqual(rc, 0)
        self.assertEqual(list(self.data_mods_dir.iterdir()), [])
        self.assertEqual(requests_seen, [("/api/admin/server-manifest", "admin-secret")])

        env = os.environ.copy()
        env["PYTHONPATH"] = str(SERVER_DIR)
        proc = subprocess.run([sys.executable, "-m", "sync_mods", "--help"], env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)


if __name__ == "__main__":
    unittest.main()
