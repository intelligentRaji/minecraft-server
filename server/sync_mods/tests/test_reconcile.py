"""Unit tests for `sync_mods/reconcile.py`."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mods import api_client, reconcile  # noqa: E402


class SyncModsReconcileTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.data_mods_dir = self.root / "data" / "mods"
        self.data_mods_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_sync_server_mods_downloads_missing_skips_matching_and_prunes_stale(self) -> None:
        create_bytes = b"create-v1"
        spark_bytes = b"spark-v1"
        (self.data_mods_dir / "create.jar").write_bytes(create_bytes)
        (self.data_mods_dir / "stale.jar").write_bytes(b"stale")

        manifest = {
            "create.jar": (
                "http://api/admin/mods/server-client/create.jar",
                hashlib.sha256(create_bytes).hexdigest(),
                len(create_bytes),
            ),
            "spark.jar": (
                "http://api/admin/mods/server-only/spark.jar",
                hashlib.sha256(spark_bytes).hexdigest(),
                len(spark_bytes),
            ),
        }

        downloaded: list[str] = []

        def _fake_download(
            url: str,
            admin_token: str,
            dst: Path,
            expected_sha256: str,
            expected_size: int,
            uid: int | None,
            gid: int | None,
        ) -> None:
            downloaded.append(dst.name)
            dst.write_bytes(spark_bytes)

        with (
            patch.object(api_client, "fetch_server_manifest", return_value=manifest),
            patch.object(api_client, "atomic_download_jar", side_effect=_fake_download),
        ):
            updated, removed, unchanged = reconcile.sync_server_mods(
                "http://api",
                "admin-secret",
                self.data_mods_dir,
            )

        self.assertEqual((updated, removed, unchanged), (1, 1, 1))
        self.assertEqual(downloaded, ["spark.jar"])
        self.assertEqual(sorted(p.name for p in self.data_mods_dir.iterdir()), ["create.jar", "spark.jar"])

    def test_sync_server_mods_dry_run_makes_zero_modifications(self) -> None:
        fresh_mods_dir = self.root / "uncreated" / "mods"
        manifest = {
            "spark.jar": ("http://api/admin/mods/server-only/spark.jar", hashlib.sha256(b"spark").hexdigest(), 5),
        }

        with (
            patch.object(api_client, "fetch_server_manifest", return_value=manifest),
            patch.object(api_client, "atomic_download_jar") as mock_download,
        ):
            updated, removed, unchanged = reconcile.sync_server_mods(
                "http://api",
                "admin-secret",
                fresh_mods_dir,
                dry_run=True,
            )

        self.assertEqual((updated, removed, unchanged), (1, 0, 0))
        mock_download.assert_not_called()
        self.assertFalse(fresh_mods_dir.exists())

    def test_mkdir_inherits_parent_ownership_when_running_as_root(self) -> None:
        fresh_mods_dir = self.root / "fresh_data" / "mods"
        fresh_mods_dir.parent.mkdir(parents=True)
        parent_stat = fresh_mods_dir.parent.stat()

        with (
            patch.object(os, "geteuid", return_value=0),
            patch.object(os, "chown") as mock_chown,
        ):
            updated, removed, unchanged = reconcile.reconcile_mods(
                ["create.jar"],
                fresh_mods_dir,
                dry_run=False,
                sync_entry=lambda name, dst, uid, gid: True,
            )

        self.assertEqual((updated, removed, unchanged), (1, 0, 0))
        mock_chown.assert_any_call(fresh_mods_dir, parent_stat.st_uid, parent_stat.st_gid)


if __name__ == "__main__":
    unittest.main()
