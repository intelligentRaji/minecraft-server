"""Isolated unit tests for static `server/datapacks/delight_worldgen_boost/sync.py`."""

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

BIOMES_REL = "data/culturaldelights/forge/biome_modifier/trees_avocado.json"
AVOCADO_REL = "data/culturaldelights/worldgen/placed_feature/trees_avocado.json"
COFFEE_REL = "data/farmersrespite/worldgen/placed_feature/patch_wild_coffee_bush.json"
EXCLUSIONS_REL = "data/dynamictrees/tags/worldgen/placed_feature/feature_canceller_exclusions.json"


def _load_sync_module() -> DatapackSyncModuleProtocol:
    spec = importlib.util.spec_from_file_location("delight_worldgen_boost_sync_under_test", DATAPACK_DIR / "sync.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(DatapackSyncModuleProtocol, module)


class TestDelightWorldgenBoostSync(unittest.TestCase):
    def setUp(self) -> None:
        self.sync = _load_sync_module()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _copied(self, rel: str) -> tuple[Path, dict[str, Any]]:
        dst = self.tmp / "delight_worldgen_boost"
        dst.mkdir()
        shutil.copy2(DATAPACK_DIR / "manifest.toml", dst / "manifest.toml")
        shutil.copytree(DATAPACK_DIR / "pack", dst / "pack")
        self.sync.DATAPACK_DIR = dst
        path = dst / "pack" / rel
        return path, json.loads(path.read_text(encoding="utf-8"))

    def _assert_rejected(self, path: Path, data: dict[str, Any], message: str) -> None:
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, message):
            self.sync.validate_and_render()

    def _run(self, *argv: str) -> str:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.sync.main(list(argv)), 0)
        return out.getvalue()

    def test_committed_pack_is_valid(self) -> None:
        payload = self.sync.validate_and_render()

        self.assertEqual(set(payload), {"pack.mcmeta", BIOMES_REL, AVOCADO_REL, COFFEE_REL, EXCLUSIONS_REL})

    def test_changed_biome_list_is_rejected(self) -> None:
        path, data = self._copied(BIOMES_REL)
        data["biomes"]["values"].pop()

        self._assert_rejected(path, data, "custom value")

    def test_changed_coffee_count_is_rejected(self) -> None:
        path, data = self._copied(COFFEE_REL)
        data["placement"][0]["count"] = 1

        self._assert_rejected(path, data, "40")

    def test_changed_avocado_rarity_is_rejected(self) -> None:
        path, data = self._copied(AVOCADO_REL)
        data["placement"][0]["chance"] = 1

        self._assert_rejected(path, data, "10")

    def test_default_avocado_heightmap_is_rejected(self) -> None:
        path, data = self._copied(AVOCADO_REL)
        data["placement"][3]["heightmap"] = "OCEAN_FLOOR"

        self._assert_rejected(path, data, "MOTION_BLOCKING_NO_LEAVES")

    def test_replacing_the_exclusion_tag_is_rejected(self) -> None:
        path, data = self._copied(EXCLUSIONS_REL)
        data["replace"] = True

        self._assert_rejected(path, data, "replace")

    def test_extra_key_is_rejected(self) -> None:
        path, data = self._copied(AVOCADO_REL)
        data["unexpected"] = 1

        self._assert_rejected(path, data, "Extra inputs are not permitted")

    def test_uppercase_feature_id_is_rejected(self) -> None:
        path, data = self._copied(EXCLUSIONS_REL)
        data["values"] = ["CulturalDelights:Trees_Avocado"]

        self._assert_rejected(path, data, "culturaldelights:trees_avocado")

    def test_secret_is_rejected(self) -> None:
        path, data = self._copied(AVOCADO_REL)
        data["secret"] = "https://discord.com/api/webhooks/123456789012345678/" + "a" * 68

        self._assert_rejected(path, data, "(?i)secret")

    def test_dry_run_leaves_target_untouched(self) -> None:
        self.sync.DATA_DIR = self.tmp

        self._run("--dry-run")

        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_apply_is_idempotent_and_prunes_stale_files(self) -> None:
        self.sync.DATA_DIR = self.tmp
        target = self.tmp / "world" / "datapacks" / "delight_worldgen_boost"

        self._run()
        stale = target / "data" / "farmersrespite" / "stale.json"
        stale.write_text("{}", encoding="utf-8")
        self._run()

        self.assertFalse(stale.exists())
        self.assertIn("0 changed", self._run())
        self.assertTrue((target / COFFEE_REL).is_file())


if __name__ == "__main__":
    unittest.main()
