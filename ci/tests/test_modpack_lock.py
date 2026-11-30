"""Unit and integration tests for ci/modpack_lock/."""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import io
import json
import os
import stat
import sys
import tempfile
import threading
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci import modpack_lock  # noqa: E402
from ci.modpack_lock import sources  # noqa: E402


class ModpackLockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.modpack_dir = self.root / "modpack"
        for cat in modpack_lock.ALL_CATEGORIES:
            (self.modpack_dir / cat).mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @staticmethod
    def _sample_entry(
        *,
        category: str = "client-only",
        filename: str = "iris.jar",
        payload: bytes = b"iris-bytes",
        source: str = "modrinth",
        url: str = "https://cdn.modrinth.com/data/abc/versions/v1/iris.jar",
        file_id: str = "",
    ) -> dict[str, object]:
        entry: dict[str, object] = {
            "category": category,
            "filename": filename,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload),
            "source": source,
        }
        if source == "modrinth":
            entry["url"] = url
        elif source == "gdrive":
            entry["file_id"] = file_id
        return entry

    @contextlib.contextmanager
    def _stub_http(
        self,
        *,
        files_by_path: dict[str, bytes] | None = None,
        version_map: dict[str, dict[str, object]] | None = None,
    ) -> Iterator[tuple[str, list[str]]]:
        requests_seen: list[str] = []
        file_map = files_by_path or {}
        versions = version_map or {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                requests_seen.append(f"GET:{self.path}")
                if self.path in file_map:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(file_map[self.path])
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:
                requests_seen.append(f"POST:{self.path}")
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if self.path == "/v2/version_files":
                    resp = {h: versions[h] for h in body.get("hashes", []) if h in versions}
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(json.dumps(resp).encode("utf-8"))
                    return
                if self.path == "/api/reload":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"reloaded":true}')
                    return
                self.send_response(404)
                self.end_headers()

            def log_message(self, format: str, *args: object) -> None:
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", requests_seen
        finally:
            server.shutdown()
            thread.join(timeout=5)
            server.server_close()

    def test_validate_lock_data_rejects_invalid_entries_and_duplicates(self) -> None:
        valid = {"schema_version": 1, "mods": [self._sample_entry()]}
        lock = modpack_lock.validate_lock_data(valid)
        self.assertEqual(len(lock.mods), 1)

        bad_cases: list[tuple[str, dict[str, object]]] = [
            ("wrong schema version", {"schema_version": 2, "mods": []}),
            ("bad category", {"schema_version": 1, "mods": [self._sample_entry(category="other")]}),
            ("traversal filename", {"schema_version": 1, "mods": [self._sample_entry(filename="../evil.jar")]}),
            ("http url", {"schema_version": 1, "mods": [self._sample_entry(url="http://cdn.example/a.jar")]}),
            ("bad gdrive id", {"schema_version": 1, "mods": [self._sample_entry(source="gdrive", file_id="bad")]}),
            (
                "duplicate server filename",
                {
                    "schema_version": 1,
                    "mods": [
                        self._sample_entry(category="server-client", filename="dup.jar"),
                        self._sample_entry(category="server-only", filename="dup.jar"),
                    ],
                },
            ),
        ]
        for label, bad in bad_cases:
            with self.subTest(case=label), self.assertRaises(ValueError):
                modpack_lock.validate_lock_data(bad)

    def test_diff_lock_categories_detects_changed_categories_only(self) -> None:
        old_lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(category="client-only", filename="iris.jar", payload=b"iris-v1"),
                    self._sample_entry(category="server-client", filename="create.jar", payload=b"create-v1"),
                ],
            }
        )
        new_lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(category="client-only", filename="iris.jar", payload=b"iris-v2"),
                    self._sample_entry(category="server-client", filename="create.jar", payload=b"create-v1"),
                ],
            }
        )
        self.assertEqual(modpack_lock.diff_lock_categories(old_lock, new_lock), {"client-only"})

    def test_generate_lockfile_resolves_modrinth_preserves_existing_and_reports_unresolved(self) -> None:
        create_bytes = b"create-mod-bytes"
        fcm_bytes = b"custom-clans-bytes"
        unknown_bytes = b"unknown-bytes"
        (self.modpack_dir / "server-client" / "create.jar").write_bytes(create_bytes)
        (self.modpack_dir / "server-client" / "fcmclans.jar").write_bytes(fcm_bytes)
        (self.modpack_dir / "server-only" / "unknown.jar").write_bytes(unknown_bytes)

        create_sha512 = hashlib.sha512(create_bytes).hexdigest()
        existing_lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(
                        category="server-client",
                        filename="fcmclans.jar",
                        payload=fcm_bytes,
                        source="gdrive",
                        file_id="1AbCdEfGhIjKlMnOpQrStUv",
                    )
                ],
            }
        )
        version_map = {
            create_sha512: {
                "id": "ver123",
                "project_id": "proj456",
                "files": [
                    {
                        "url": "https://cdn.modrinth.com/data/proj456/versions/ver123/create.jar",
                        "hashes": {"sha512": create_sha512},
                    }
                ],
            }
        }

        with (
            self._stub_http(version_map=version_map) as (base_url, _),
            patch.object(sources, "MODRINTH_VERSION_FILES_URL", f"{base_url}/v2/version_files"),
        ):
            lock, unresolved = modpack_lock.generate_lockfile(
                self.modpack_dir,
                existing_lock=existing_lock,
            )

        self.assertEqual(unresolved, ["server-only/unknown.jar"])
        by_name = {m.filename: m for m in lock.mods}
        self.assertEqual(by_name["create.jar"].source, "modrinth")
        self.assertEqual(by_name["create.jar"].project_id, "proj456")
        self.assertEqual(by_name["fcmclans.jar"].source, "gdrive")
        self.assertEqual(by_name["fcmclans.jar"].file_id, "1AbCdEfGhIjKlMnOpQrStUv")

    def test_sync_modpack_from_lock_skips_matching_prunes_stale_and_downloads_gdrive_and_modrinth(self) -> None:
        create_bytes = b"create-v2"
        custom_bytes = b"custom-mod-payload"
        cached_bytes = b"cached-iris"

        fake_gdrive = self.root / "fake-gdrive.sh"
        fake_payload_src = self.root / "gdrive-source.jar"
        fake_payload_src.write_bytes(custom_bytes)
        fake_gdrive.write_text(
            f"#!/bin/sh\ncp {str(fake_payload_src)!r} \"$5\"\n",
            encoding="utf-8",
        )
        os.chmod(fake_gdrive, 0o755)

        (self.modpack_dir / "client-only" / "iris.jar").write_bytes(cached_bytes)
        (self.modpack_dir / "client-only" / ".gitkeep").write_text("", encoding="utf-8")
        (self.modpack_dir / "server-client" / "stale.jar").write_bytes(b"stale")

        lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    {
                        **self._sample_entry(category="client-only", filename="iris.jar", payload=cached_bytes),
                    },
                    {
                        **self._sample_entry(
                            category="server-client",
                            filename="create.jar",
                            payload=create_bytes,
                            url="https://cdn.modrinth.com/data/abc/v2/create.jar",
                        ),
                    },
                    {
                        **self._sample_entry(
                            category="server-only",
                            filename="custom.jar",
                            payload=custom_bytes,
                            source="gdrive",
                            file_id="1AbCdEfGhIjKlMnOpQrStUv",
                        ),
                    },
                ],
            }
        )
        with patch.object(
            sources.urllib.request,
            "urlopen",
            side_effect=lambda req, timeout=30.0: io.BytesIO(create_bytes),
        ):
            changed_cats, updated, removed, unchanged = modpack_lock.sync_modpack_from_lock(
                lock,
                self.modpack_dir,
                gdrive_binary=str(fake_gdrive),
            )

        self.assertEqual(changed_cats, {"server-client", "server-only"})
        self.assertEqual((updated, removed, unchanged), (2, 1, 1))
        self.assertTrue((self.modpack_dir / "client-only" / ".gitkeep").is_file())
        self.assertFalse((self.modpack_dir / "server-client" / "stale.jar").exists())
        self.assertEqual((self.modpack_dir / "server-client" / "create.jar").read_bytes(), create_bytes)
        self.assertEqual((self.modpack_dir / "server-only" / "custom.jar").read_bytes(), custom_bytes)
        self.assertEqual(stat.S_IMODE((self.modpack_dir / "server-only" / "custom.jar").stat().st_mode), 0o644)

    def test_download_verified_jar_rejects_sha256_mismatch(self) -> None:
        expected = b"expected-bytes"
        dst = self.modpack_dir / "client-only" / "iris.jar"
        dst.write_bytes(b"original")
        entry = modpack_lock.LockedMod(
            category="client-only",
            filename="iris.jar",
            sha256=hashlib.sha256(expected).hexdigest(),
            size=len(expected),
            source="modrinth",
            url="https://cdn.modrinth.com/data/a/b/iris.jar",
        )
        with (
            patch.object(sources.urllib.request, "urlopen", return_value=io.BytesIO(b"X" * len(expected))),
            self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"),
        ):
            sources.download_verified_jar(entry, dst)
        self.assertEqual(dst.read_bytes(), b"original")

    def test_cli_check_and_sync_dry_run_with_reload(self) -> None:
        lock_file = self.root / "modpack.lock.json"
        payload = b"client-mod-v1"
        lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [self._sample_entry(category="client-only", filename="iris.jar", payload=payload)],
            }
        )
        lock_file.write_text(modpack_lock.dump_lockfile(lock), encoding="utf-8")

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(modpack_lock.main(["check", "--lock", str(lock_file)]), 0)
            self.assertEqual(
                modpack_lock.main(
                    [
                        "sync",
                        "--lock",
                        str(lock_file),
                        "--modpack-dir",
                        str(self.modpack_dir),
                        "--dry-run",
                        "--reload",
                    ]
                ),
                0,
            )
        self.assertIn("[OK]", stdout.getvalue())
        self.assertIn("[DRY-RUN] Would POST", stdout.getvalue())
        self.assertFalse((self.modpack_dir / "client-only" / "iris.jar").exists())


if __name__ == "__main__":
    unittest.main()
