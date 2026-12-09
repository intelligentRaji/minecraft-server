"""Isolated unit tests for static `server/datapacks/tf_larger_biomes/sync.py`."""

from __future__ import annotations

import importlib.util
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

STACK_REL = "data/twilightforest/twilight/biome_layer_stack/random_forest_biomes.json"


def _load_sync_module() -> DatapackSyncModuleProtocol:
    spec = importlib.util.spec_from_file_location(
        "tf_larger_biomes_sync_under_test", DATAPACK_DIR / "sync.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(DatapackSyncModuleProtocol, module)


def _count_zoom_layers(node: dict[str, Any]) -> int:
    count = 1 if node.get("layer_type") == "twilightforest:zoom" else 0
    parent = node.get("parent")
    if isinstance(parent, dict):
        return count + _count_zoom_layers(parent)
    return count


class TestTfLargerBiomesSync(unittest.TestCase):
    """Verify Pydantic v2 static validation, invariants, dry-run, idempotency, and pruning."""

    def setUp(self) -> None:
        self.sync = _load_sync_module()

    def _copy_slice(self, tmp_root: Path) -> Path:
        dst = tmp_root / "tf_larger_biomes"
        dst.mkdir()
        shutil.copy2(DATAPACK_DIR / "manifest.toml", dst / "manifest.toml")
        shutil.copytree(DATAPACK_DIR / "pack", dst / "pack")
        return dst

    def test_live_repo_pack_validates_with_expected_zoom_depth(self) -> None:
        payload = self.sync.validate_and_render()
        self.assertEqual(set(payload.keys()), {"pack.mcmeta", STACK_REL})

        mcmeta = json.loads(payload["pack.mcmeta"].decode("utf-8"))
        self.assertEqual(mcmeta["pack"]["pack_format"], 15)

        stack = json.loads(payload[STACK_REL].decode("utf-8"))
        self.assertEqual(_count_zoom_layers(stack), 8)
        self.assertEqual(stack["salt"], 1007)
        self.assertFalse(stack["fuzzy"])

    def test_pydantic_rejects_too_many_or_too_few_zoom_layers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = self._copy_slice(Path(tmp))
            self.sync.DATAPACK_DIR = dp_dir
            stack_path = dp_dir / "pack" / STACK_REL
            base = json.loads(stack_path.read_text(encoding="utf-8"))

            # 10 total zoom layers (> MAX_ZOOM_LAYERS=9) -> rejected
            too_deep = base
            for salt in (1008, 1009):
                too_deep = {
                    "parent": too_deep,
                    "fuzzy": False,
                    "layer_type": "twilightforest:zoom",
                    "salt": salt,
                }
            stack_path.write_text(json.dumps(too_deep, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_and_render()
            self.assertIn("Total twilightforest:zoom layers must be within [6, 9]", str(ctx.exception))

            # Unwrap 3 zoom layers -> 5 total (< MIN_ZOOM_LAYERS=6) -> rejected
            too_shallow = base["parent"]["parent"]["parent"]
            stack_path.write_text(json.dumps(too_shallow, indent=2) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_and_render()
            self.assertIn("Total twilightforest:zoom layers must be within [6, 9]", str(ctx.exception))

    def test_pydantic_rejects_extra_keys_wrong_types_and_uppercase_biomes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = self._copy_slice(Path(tmp))
            self.sync.DATAPACK_DIR = dp_dir
            stack_path = dp_dir / "pack" / STACK_REL
            base = json.loads(stack_path.read_text(encoding="utf-8"))

            # Extra key
            bad_extra = dict(base, unexpected=123)
            stack_path.write_text(json.dumps(bad_extra), encoding="utf-8")
            with self.assertRaises(ValueError):
                self.sync.validate_and_render()

            # Non-strict type (string salt)
            bad_type = dict(base, salt="1006")
            stack_path.write_text(json.dumps(bad_type), encoding="utf-8")
            with self.assertRaises(ValueError):
                self.sync.validate_and_render()

            # Uppercase biome ID deep inside the stack
            bad_biome = json.loads(json.dumps(base))
            cursor = bad_biome
            while "bordering_biome" not in cursor:
                cursor = cursor["parent"]
            cursor["bordering_biome"] = "TwilightForest:thornlands"
            stack_path.write_text(json.dumps(bad_biome), encoding="utf-8")
            with self.assertRaises(ValueError):
                self.sync.validate_and_render()

    def test_secret_guard_rejects_webhook_in_pack_mcmeta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = self._copy_slice(Path(tmp))
            self.sync.DATAPACK_DIR = dp_dir
            (dp_dir / "pack" / "pack.mcmeta").write_text(
                json.dumps({
                    "pack": {
                        "pack_format": 15,
                        "description": "https://discord.com/api/webhooks/123456/secret_token",
                    }
                }),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_and_render()
            self.assertIn("Discord Webhook URL", str(ctx.exception))

    def test_cli_dry_run_apply_idempotency_and_stale_pruning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dp_dir = self._copy_slice(root)
            data_dir = root / "data"
            self.sync.DATAPACK_DIR = dp_dir
            self.sync.DATA_DIR = data_dir

            target = data_dir / "world" / "datapacks" / "tf_larger_biomes"

            # Dry-run writes nothing
            self.assertEqual(self.sync.main(["--dry-run"]), 0)
            self.assertFalse(target.exists())

            # Apply places files
            self.assertEqual(self.sync.main([]), 0)
            self.assertTrue((target / "pack.mcmeta").is_file())
            self.assertTrue((target / STACK_REL).is_file())

            # Idempotent re-run
            payload = self.sync.validate_and_render()
            self.assertEqual(self.sync.apply_datapack(payload, dry_run=False), (0, 2, 0))

            # Stale file inside target directory gets pruned
            stale = target / "data" / "twilightforest" / "stale.json"
            stale.write_text("{}", encoding="utf-8")
            self.assertEqual(self.sync.apply_datapack(payload, dry_run=False), (0, 2, 1))
            self.assertFalse(stale.exists())


if __name__ == "__main__":
    unittest.main()
