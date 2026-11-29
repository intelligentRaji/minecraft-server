"""Unit tests for `sync_mod_configurations/paths.py`."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mod_configurations import paths  # noqa: E402


class SyncModConfigurationsPathsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_resolve_mods_dir_precedence(self) -> None:
        server_root = self.root / "server"
        (server_root / "mods").mkdir(parents=True)

        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(paths.resolve_mods_dir(server_root), server_root / "mods")

        with patch.dict(os.environ, {"MOD_CONFIGS_DIR": "   "}, clear=True):
            self.assertEqual(paths.resolve_mods_dir(server_root), server_root / "mods")

        (server_root / "mod_configs").mkdir(parents=True)
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(paths.resolve_mods_dir(server_root), server_root / "mod_configs")

        custom = self.root / "custom_configs"
        with patch.dict(os.environ, {"MOD_CONFIGS_DIR": str(custom)}, clear=True):
            self.assertEqual(paths.resolve_mods_dir(server_root), custom)

    def test_resolve_data_dir_precedence(self) -> None:
        server_root = self.root / "opt" / "mc-sync"
        (server_root / "data").mkdir(parents=True)
        env_data = self.root / "env-data"
        arg_data = self.root / "arg-data"

        with patch.dict(os.environ, {"MC_DATA_DIR": str(env_data)}, clear=True):
            self.assertEqual(paths.resolve_data_dir(server_root, arg_data), arg_data)
            self.assertEqual(paths.resolve_data_dir(server_root, "   "), env_data)
            self.assertEqual(paths.resolve_data_dir(server_root), env_data)

        with patch.dict(os.environ, {"MC_DATA_DIR": "   "}, clear=True):
            self.assertEqual(paths.resolve_data_dir(server_root), server_root / "data")


if __name__ == "__main__":
    unittest.main()
