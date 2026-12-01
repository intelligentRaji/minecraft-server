"""Unit tests for `mods/_bridge/files.py`."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

MODS_DIR = Path(__file__).resolve().parent.parent.parent
if str(MODS_DIR) not in sys.path:
    sys.path.insert(0, str(MODS_DIR))

from _bridge.files import (  # noqa: E402
    apply_static_files,
    atomic_write_bytes,
    check_forbidden_entries,
    resolve_data_dir,
    sync_static_file,
)


class BridgeFilesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_check_forbidden_entries_rejects_names_suffixes_and_symlinks(self) -> None:
        configs = self.root / "configs"
        configs.mkdir()
        (configs / "tasks").mkdir()
        (configs / "backup.zip").write_bytes(b"zip")
        (configs / "link.json").symlink_to(configs / "backup.zip")

        errors = check_forbidden_entries(
            configs,
            forbidden_names=("tasks",),
            forbidden_suffixes=(".zip",),
        )
        self.assertTrue(any("tasks" in e for e in errors))
        self.assertTrue(any("backup.zip" in e for e in errors))
        self.assertTrue(any("Symlinks are forbidden" in e for e in errors))

    def test_sync_static_file_atomic_mode_preservation_and_idempotency(self) -> None:
        target = self.root / "data" / "config.json"
        self.assertTrue(sync_static_file(target, b'{"a": 1}\n', dry_run=True))
        self.assertFalse(target.exists())

        self.assertTrue(sync_static_file(target, b'{"a": 1}\n', dry_run=False))
        self.assertTrue(target.exists())
        self.assertFalse(sync_static_file(target, b'{"a": 1}\n', dry_run=False))

        target.chmod(0o640)
        self.assertTrue(sync_static_file(target, b'{"a": 2}\n', dry_run=False))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)
        self.assertEqual(target.read_bytes(), b'{"a": 2}\n')

    def test_apply_static_files_dry_run_apply_and_idempotency(self) -> None:
        data_dir = self.root / "data"
        static_files = {
            "settings.toml": ("config", "settings.toml"),
            "rules.json": ("config", "rules.json"),
        }
        loaded = {
            "settings.toml": b"enabled = true\n",
            "rules.json": b'["rule 1"]\n',
        }

        self.assertEqual(apply_static_files(static_files, data_dir, loaded, dry_run=True), (2, 0))
        self.assertFalse((data_dir / "config" / "settings.toml").exists())

        self.assertEqual(apply_static_files(static_files, data_dir, loaded, dry_run=False), (2, 0))
        self.assertTrue((data_dir / "config" / "settings.toml").exists())
        self.assertEqual(apply_static_files(static_files, data_dir, loaded, dry_run=False), (0, 2))

    def test_resolve_data_dir_precedence(self) -> None:
        orig_data_env = os.environ.pop("MC_DATA_DIR", None)
        orig_local_env = os.environ.pop("MC_LOCAL_DIR", None)
        try:
            repo_dir = self.root / "repo"
            server_dir = repo_dir / "server"
            server_dir.mkdir(parents=True)
            # 4. No data/ or MC_LOCAL_DIR -> deploy/local/data
            self.assertEqual(resolve_data_dir(server_dir), repo_dir / "deploy" / "local" / "data")

            # 3. MC_LOCAL_DIR/data wins over deploy/local fallback
            external_local = self.root / "mc-local"
            os.environ["MC_LOCAL_DIR"] = str(external_local)
            self.assertEqual(resolve_data_dir(server_dir), external_local / "data")
            os.environ.pop("MC_LOCAL_DIR", None)

            # 2. Existing data/ dir wins over local fallback (e.g., container /data)
            (server_dir / "data").mkdir()
            self.assertEqual(resolve_data_dir(server_dir), server_dir / "data")

            # 5. Non-'server' root falls back to <root>/data
            other_dir = self.root / "runtime"
            other_dir.mkdir()
            self.assertEqual(resolve_data_dir(other_dir), other_dir / "data")

            # 1. MC_DATA_DIR env var overrides everything
            custom_data = self.root / "custom-data"
            os.environ["MC_DATA_DIR"] = str(custom_data)
            self.assertEqual(resolve_data_dir(server_dir), custom_data)
        finally:
            if orig_data_env is None:
                os.environ.pop("MC_DATA_DIR", None)
            else:
                os.environ["MC_DATA_DIR"] = orig_data_env
            if orig_local_env is None:
                os.environ.pop("MC_LOCAL_DIR", None)
            else:
                os.environ["MC_LOCAL_DIR"] = orig_local_env

    def test_atomic_write_bytes_inherits_ancestor_ownership_for_new_dirs(self) -> None:
        data_root = self.root / "fresh_data"
        data_root.mkdir()
        root_stat = data_root.stat()
        target = data_root / "config" / "nested" / "mod.toml"

        with patch("_bridge.files.os.chown") as mock_chown:
            atomic_write_bytes(target, b"key = true\n")

        self.assertEqual(target.read_bytes(), b"key = true\n")
        self.assertIn(call(data_root / "config", root_stat.st_uid, root_stat.st_gid), mock_chown.call_args_list)
        self.assertIn(
            call(data_root / "config" / "nested", root_stat.st_uid, root_stat.st_gid),
            mock_chown.call_args_list,
        )
        tmp_chowns = [
            c.args
            for c in mock_chown.call_args_list
            if isinstance(c.args[0], Path)
            and c.args[0].parent == data_root / "config" / "nested"
            and c.args[0].name.startswith(".mod.toml.")
        ]
        self.assertEqual(len(tmp_chowns), 1)
        self.assertEqual(tmp_chowns[0][1:], (root_stat.st_uid, root_stat.st_gid))

    def test_atomic_write_bytes_suppresses_chown_permission_error(self) -> None:
        target = self.root / "nested" / "file.toml"
        with patch("_bridge.files.os.chown", side_effect=PermissionError("denied")):
            atomic_write_bytes(target, b"ok = true\n")
        self.assertEqual(target.read_bytes(), b"ok = true\n")


if __name__ == "__main__":
    unittest.main()
