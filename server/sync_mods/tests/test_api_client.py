"""Unit tests for `sync_mods/api_client.py`."""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
from collections.abc import Generator
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mods import api_client  # noqa: E402


class SyncModsApiClientTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @contextlib.contextmanager
    def _stub_server(
        self,
        *,
        health_status: int = 200,
        manifest_payload: object | None = None,
        files_by_url: dict[str, bytes] | None = None,
    ) -> Generator[tuple[str, list[tuple[str, str | None]]]]:
        seen: list[tuple[str, str | None]] = []
        file_map = files_by_url or {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                token = self.headers.get("X-Admin-Token")
                seen.append((self.path, token))
                if self.path == "/health":
                    self.send_response(health_status)
                    self.end_headers()
                    return
                if token != "admin-secret":
                    self.send_response(401)
                    self.end_headers()
                    return
                if self.path == "/api/admin/server-manifest":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(manifest_payload).encode("utf-8"))
                    return
                if self.path in file_map:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(file_map[self.path])
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                token = self.headers.get("X-Admin-Token")
                seen.append((f"POST:{self.path}", token))
                if self.path != "/api/reload" or token != "admin-secret":
                    self.send_response(401 if token != "admin-secret" else 404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"changed":true,"version":"v2","notified_clients":1}')

            def log_message(self, format: str, *args: object) -> None:
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", seen
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()

    def test_health_and_reload_endpoints(self) -> None:
        with self._stub_server(health_status=503) as (bad_url, _), self.assertRaises(urllib.error.HTTPError):
            api_client.check_modsync_health(bad_url)

        with self._stub_server() as (ok_url, seen):
            api_client.check_modsync_health(ok_url)
            payload = api_client.trigger_modsync_reload(ok_url, "admin-secret")
            self.assertEqual(payload["version"], "v2")
            self.assertEqual(payload["notified_clients"], 1)
            self.assertEqual(seen, [("/health", None), ("POST:/api/reload", "admin-secret")])

        with self.assertRaisesRegex(RuntimeError, "MODSYNC_ADMIN_TOKEN"):
            api_client.trigger_modsync_reload("http://127.0.0.1:8080", "")

    def test_fetch_server_manifest_validates_entries(self) -> None:
        payload = b"create-bytes"
        valid_hash = hashlib.sha256(payload).hexdigest()
        manifest = {
            "mods": [
                {
                    "category": "server-client",
                    "filename": "create.jar",
                    "sha256": valid_hash.upper(),
                    "size": len(payload),
                    "url": "/api/admin/mods/server-client/create.jar",
                }
            ]
        }

        with self._stub_server(manifest_payload=manifest) as (base_url, _):
            desired = api_client.fetch_server_manifest(base_url, "admin-secret")
            self.assertEqual(
                desired,
                {"create.jar": (f"{base_url}/api/admin/mods/server-client/create.jar", valid_hash, len(payload))},
            )

        with self.assertRaisesRegex(RuntimeError, "MODSYNC_ADMIN_TOKEN"):
            api_client.fetch_server_manifest("http://127.0.0.1:8080", "")

        bad_payloads: list[tuple[str, object]] = [
            ("missing mods list", {"mods": "bad"}),
            ("non-dict entry", {"mods": ["bad"]}),
            (
                "client-only category",
                {
                    "mods": [
                        {
                            "category": "client-only",
                            "filename": "iris.jar",
                            "sha256": valid_hash,
                            "size": 7,
                            "url": "/api/admin/mods/client-only/iris.jar",
                        }
                    ]
                },
            ),
            (
                "path traversal filename",
                {
                    "mods": [
                        {
                            "category": "server-only",
                            "filename": "../evil.jar",
                            "sha256": valid_hash,
                            "size": 7,
                            "url": "/api/admin/mods/server-only/evil.jar",
                        }
                    ]
                },
            ),
            (
                "malformed sha256",
                {
                    "mods": [
                        {
                            "category": "server-only",
                            "filename": "mod.jar",
                            "sha256": "not-hex",
                            "size": 7,
                            "url": "/api/admin/mods/server-only/mod.jar",
                        }
                    ]
                },
            ),
            (
                "boolean size",
                {
                    "mods": [
                        {
                            "category": "server-only",
                            "filename": "mod.jar",
                            "sha256": valid_hash,
                            "size": True,
                            "url": "/api/admin/mods/server-only/mod.jar",
                        }
                    ]
                },
            ),
            (
                "unexpected download prefix",
                {
                    "mods": [
                        {
                            "category": "server-only",
                            "filename": "mod.jar",
                            "sha256": valid_hash,
                            "size": 7,
                            "url": "/api/mods/server-only/mod.jar",
                        }
                    ]
                },
            ),
            (
                "duplicate filename across server categories",
                {
                    "mods": [
                        {
                            "category": "server-client",
                            "filename": "dup.jar",
                            "sha256": valid_hash,
                            "size": 7,
                            "url": "/api/admin/mods/server-client/dup.jar",
                        },
                        {
                            "category": "server-only",
                            "filename": "dup.jar",
                            "sha256": valid_hash,
                            "size": 7,
                            "url": "/api/admin/mods/server-only/dup.jar",
                        },
                    ]
                },
            ),
        ]

        for label, bad_manifest in bad_payloads:
            with (
                self.subTest(case=label),
                self._stub_server(manifest_payload=bad_manifest) as (base_url, _),
                self.assertRaises(RuntimeError),
            ):
                api_client.fetch_server_manifest(base_url, "admin-secret")

    def test_atomic_download_jar_verifies_hash_and_size(self) -> None:
        good_bytes = b"valid-jar-payload"
        good_sha = hashlib.sha256(good_bytes).hexdigest()
        dst = self.root / "create.jar"
        dst.write_bytes(b"existing")

        with (
            self._stub_server(files_by_url={"/mod.jar": b"short"}) as (base_url, _),
            self.assertRaisesRegex(RuntimeError, "size mismatch"),
        ):
            api_client.atomic_download_jar(
                f"{base_url}/mod.jar",
                "admin-secret",
                dst,
                good_sha,
                len(good_bytes),
                None,
                None,
            )
        self.assertEqual(dst.read_bytes(), b"existing")

        with (
            self._stub_server(files_by_url={"/mod.jar": b"X" * len(good_bytes)}) as (base_url, _),
            self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"),
        ):
            api_client.atomic_download_jar(
                f"{base_url}/mod.jar",
                "admin-secret",
                dst,
                good_sha,
                len(good_bytes),
                None,
                None,
            )
        self.assertEqual(dst.read_bytes(), b"existing")

        with self._stub_server(files_by_url={"/mod.jar": good_bytes}) as (base_url, _):
            api_client.atomic_download_jar(
                f"{base_url}/mod.jar",
                "admin-secret",
                dst,
                good_sha,
                len(good_bytes),
                None,
                None,
            )
        self.assertEqual(dst.read_bytes(), good_bytes)


if __name__ == "__main__":
    unittest.main()
