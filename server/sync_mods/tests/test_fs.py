"""Unit tests for `sync_mods/fs.py`."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import IO
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mods import fs  # noqa: E402


class SyncModsFsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_resolve_data_mods_dir_precedence(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(fs.resolve_data_mods_dir(), Path("/data/mods"))
            self.assertEqual(fs.resolve_data_mods_dir("   "), Path("/data/mods"))

        with patch.dict("os.environ", {"MC_DATA_DIR": "   "}, clear=True):
            self.assertEqual(fs.resolve_data_mods_dir(), Path("/data/mods"))

        with patch.dict("os.environ", {"MC_DATA_DIR": str(self.root / "env-data")}, clear=True):
            self.assertEqual(fs.resolve_data_mods_dir(), self.root / "env-data" / "mods")
            self.assertEqual(fs.resolve_data_mods_dir(self.root / "arg-data"), self.root / "arg-data" / "mods")

    def test_sha256_file_streams_large_content(self) -> None:
        payload = b"mod-bytes-" * 150_000
        target = self.root / "mod.jar"
        target.write_bytes(payload)
        self.assertEqual(fs.sha256_file(target), hashlib.sha256(payload).hexdigest())

    def test_collect_jars_filters_non_jars_dirs_and_symlinks(self) -> None:
        mods_dir = self.root / "mods"
        self.assertEqual(fs.collect_jars(mods_dir), {})

        mods_dir.mkdir()
        jar_a = mods_dir / "alpha.jar"
        jar_b = mods_dir / "beta.jar"
        jar_a.write_bytes(b"a")
        jar_b.write_bytes(b"b")
        (mods_dir / "notes.txt").write_text("ignore", encoding="utf-8")
        (mods_dir / "nested.jar").mkdir()
        (mods_dir / "link.jar").symlink_to(jar_a)

        self.assertEqual(fs.collect_jars(mods_dir), {"alpha.jar": jar_a, "beta.jar": jar_b})

    def test_resolve_target_ownership_walks_to_nearest_existing_parent(self) -> None:
        parent_stat = self.root.stat()
        uid, gid = fs.resolve_target_ownership(self.root / "missing" / "mods")
        self.assertEqual((uid, gid), (parent_stat.st_uid, parent_stat.st_gid))

    def test_atomic_write_stream_applies_mode_ownership_and_cleans_up_on_error(self) -> None:
        dst = self.root / "nested" / "mod.jar"

        def _write_ok(handle: IO[bytes]) -> None:
            handle.write(b"jar-data")

        with (
            patch.object(os, "geteuid", return_value=0),
            patch.object(os, "chown") as mock_chown,
        ):
            fs.atomic_write_stream(dst, 1000, 1000, _write_ok)

        self.assertEqual(dst.read_bytes(), b"jar-data")
        self.assertEqual(dst.stat().st_mode & 0o777, 0o644)
        mock_chown.assert_called_once()
        self.assertEqual(mock_chown.call_args.args[1:], (1000, 1000))

        def _failing_writer(handle: object) -> None:
            raise RuntimeError("boom")

        with self.assertRaisesRegex(RuntimeError, "boom"):
            fs.atomic_write_stream(dst, None, None, _failing_writer)

        self.assertEqual(dst.read_bytes(), b"jar-data")
        self.assertEqual([p.name for p in dst.parent.iterdir()], ["mod.jar"])


if __name__ == "__main__":
    unittest.main()
