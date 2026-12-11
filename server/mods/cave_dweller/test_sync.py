#!/usr/bin/env python3
"""Unit tests for mods/cave_dweller/sync.py."""

from __future__ import annotations

import importlib.util
import io
import re
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from _bridge import SyncModuleProtocol

MOD_DIR = Path(__file__).resolve().parent
REL_PATH = "serverconfig/cave_dweller-server.toml"


def load_sync_module() -> SyncModuleProtocol:
    spec = importlib.util.spec_from_file_location("cave_dweller_sync", MOD_DIR / "sync.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("Could not load sync.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("SyncModuleProtocol", module)


class CaveDwellerSyncTest(unittest.TestCase):
    def setUp(self) -> None:
        self.sync = load_sync_module()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        shutil.copytree(MOD_DIR / "configs", root / "configs")
        self.data_dir = root / "data"
        self.data_dir.mkdir()
        self.config = root / "configs" / REL_PATH
        self.sync.CONFIGS_DIR = root / "configs"
        self.sync.DATA_DIR = self.data_dir

    def _set(self, key: str, value: str) -> None:
        text, count = re.subn(
            rf"^(\s*{key} = ).*$", rf"\g<1>{value}", self.config.read_text("utf-8"), flags=re.M
        )
        self.assertEqual(count, 1)
        self.config.write_text(text, "utf-8")

    def _run(self, *argv: str) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(self.sync.main(list(argv)), 0)
        return out.getvalue()

    def _assert_rejected(self, message: str) -> None:
        with self.assertRaisesRegex(ValueError, message):
            self.sync.validate_configs()

    def test_committed_config_is_valid(self) -> None:
        self.assertEqual(set(load_sync_module().validate_configs()), {REL_PATH})

    def test_apply_places_file_and_is_idempotent(self) -> None:
        self.assertIn("1 changed", self._run())

        self.assertIn("0 changed, 1 unchanged", self._run())
        target = self.data_dir / "world" / "serverconfig" / "cave_dweller-server.toml"
        self.assertTrue(target.is_file())

    def test_dry_run_writes_nothing(self) -> None:
        self._run("--dry-run")

        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_out_of_range_value_is_rejected(self) -> None:
        self._set("spawn_distance", "65")

        self._assert_rejected("spawn_distance")

    def test_wrong_type_is_rejected(self) -> None:
        self._set("can_climb", '"true"')

        self._assert_rejected("can_climb")

    def test_changed_custom_values_are_rejected(self) -> None:
        original = self.config.read_text("utf-8")
        mod_defaults = {
            "can_spawn_min": "300",
            "can_spawn_max": "600",
            "can_spawn_cooldown_chance": "0.4",
            "reset_noise_min": "240",
            "reset_noise_max": "360",
            "spawn_chance_per_tick": "0.005",
            "can_disable_shields": "false",
            "maximum_health": "60.0",
            "attack_damage": "6.0",
            "maximum_amount": "3",
            "only_play_noise_to_target": "false",
        }
        for key, value in mod_defaults.items():
            with self.subTest(key=key):
                self.config.write_text(original, "utf-8")
                self._set(key, value)

                self._assert_rejected(rf"{key}\]: .*server customization")

    def test_unknown_key_is_rejected(self) -> None:
        self.config.write_text(self.config.read_text("utf-8") + "\n\tunknown = 1\n", "utf-8")

        self._assert_rejected("Extra inputs are not permitted")

    def test_secret_is_rejected(self) -> None:
        webhook = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68
        self.config.write_text(
            self.config.read_text("utf-8") + f'\n\tsecret = "{webhook}"\n', "utf-8"
        )

        self._assert_rejected("Discord Webhook URL")

    def test_unexpected_file_is_rejected(self) -> None:
        (self.config.parent / "extra.db").write_text("x", "utf-8")

        self._assert_rejected("extra.db")


if __name__ == "__main__":
    unittest.main()
