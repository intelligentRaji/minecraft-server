"""Isolated unit tests for static `server/datapacks/farmersrespite_kettle_fix/sync.py`."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast

DATAPACK_DIR = Path(__file__).resolve().parent
DATAPACKS_DIR = DATAPACK_DIR.parent
if str(DATAPACKS_DIR) not in sys.path:
    sys.path.insert(0, str(DATAPACKS_DIR))

from _bridge.cli import DatapackSyncModuleProtocol  # noqa: E402

LOOT_REL = "data/farmersrespite/loot_tables/blocks/kettle.json"


def _load_sync_module() -> DatapackSyncModuleProtocol:
    spec = importlib.util.spec_from_file_location(
        "farmersrespite_kettle_fix_sync_under_test", DATAPACK_DIR / "sync.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(DatapackSyncModuleProtocol, module)


class TestFarmersRespiteKettleFixSync(unittest.TestCase):
    def setUp(self) -> None:
        self.sync = _load_sync_module()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _use_copied_slice(self) -> Path:
        dst = self.tmp / "farmersrespite_kettle_fix"
        dst.mkdir()
        shutil.copy2(DATAPACK_DIR / "manifest.toml", dst / "manifest.toml")
        shutil.copytree(DATAPACK_DIR / "pack", dst / "pack")
        self.sync.DATAPACK_DIR = dst
        return dst / "pack" / LOOT_REL

    def _assert_rejected(self, path: Path, table: dict[str, Any], message: str) -> None:
        path.write_text(json.dumps(table), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, message):
            self.sync.validate_and_render()

    def _run(self, *argv: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.sync.main(list(argv)), 0)
        return out.getvalue()

    def test_committed_pack_drops_the_kettle(self) -> None:
        payload = self.sync.validate_and_render()

        self.assertEqual(set(payload), {"pack.mcmeta", LOOT_REL})
        entry = json.loads(payload[LOOT_REL])["pools"][0]["entries"][0]
        self.assertEqual(entry["name"], "farmersrespite:kettle")

    def test_broken_copy_meal_function_is_rejected(self) -> None:
        path = self._use_copied_slice()
        table = json.loads(path.read_text(encoding="utf-8"))
        table["pools"][0]["entries"][0]["functions"] = [{"function": "farmersrespite:copy_meal"}]

        self._assert_rejected(path, table, "minecraft:copy_name")

    def test_extra_key_is_rejected(self) -> None:
        path = self._use_copied_slice()
        table = json.loads(path.read_text(encoding="utf-8"))
        table["unexpected"] = 1

        self._assert_rejected(path, table, "Extra inputs are not permitted")

    def test_wrong_rolls_type_is_rejected(self) -> None:
        path = self._use_copied_slice()
        table = json.loads(path.read_text(encoding="utf-8"))
        table["pools"][0]["rolls"] = "1"

        self._assert_rejected(path, table, "rolls")

    def test_uppercase_item_id_is_rejected(self) -> None:
        path = self._use_copied_slice()
        table = json.loads(path.read_text(encoding="utf-8"))
        table["pools"][0]["entries"][0]["name"] = "FarmersRespite:Kettle"

        self._assert_rejected(path, table, "farmersrespite:kettle")

    def test_secret_is_rejected(self) -> None:
        path = self._use_copied_slice()
        table = json.loads(path.read_text(encoding="utf-8"))
        table["secret"] = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68

        self._assert_rejected(path, table, "(?i)secret")

    def test_dry_run_leaves_target_untouched(self) -> None:
        self.sync.DATA_DIR = self.tmp

        self._run("--dry-run")

        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_apply_is_idempotent_and_prunes_stale_files(self) -> None:
        self.sync.DATA_DIR = self.tmp
        target = self.tmp / "world" / "datapacks" / "farmersrespite_kettle_fix"

        self._run()
        stale = target / "data" / "farmersrespite" / "stale.json"
        stale.write_text("{}", encoding="utf-8")
        self._run()

        self.assertFalse(stale.exists())
        self.assertIn("0 changed", self._run())
        self.assertTrue((target / LOOT_REL).is_file())


if __name__ == "__main__":
    unittest.main()
