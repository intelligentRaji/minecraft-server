"""Unit tests for filesystem guards, atomic sync, and pruning in `datapacks/_bridge/files.py`."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

DATAPACKS_DIR = Path(__file__).resolve().parents[2]
if str(DATAPACKS_DIR) not in sys.path:
    sys.path.insert(0, str(DATAPACKS_DIR))

from _bridge.files import (  # noqa: E402
    check_forbidden_entries,
    resolve_world_datapacks_dir,
    sync_datapack_directory,
    validate_datapack_rel_path,
)


class TestBridgeFiles(unittest.TestCase):
    """Verify path guards, atomic writes, idempotency, and stale file pruning."""

    def test_validate_datapack_rel_path_accepts_valid_paths(self) -> None:
        self.assertEqual(validate_datapack_rel_path("pack.mcmeta"), [])
        self.assertEqual(validate_datapack_rel_path("pack.png"), [])
        self.assertEqual(
            validate_datapack_rel_path("data/twilightforest/twilight/biome_layer_stack/random.json"),
            [],
        )

    def test_validate_datapack_rel_path_rejects_uppercase_traversal_and_bad_roots(self) -> None:
        self.assertTrue(validate_datapack_rel_path("data/twilightforest/BadCase.json"))
        self.assertTrue(validate_datapack_rel_path("data/BadNS/file.json"))
        self.assertTrue(validate_datapack_rel_path("../escape.json"))
        self.assertTrue(validate_datapack_rel_path("assets/minecraft/textures/a.png"))
        self.assertTrue(validate_datapack_rel_path("README.md"))

    def test_sync_datapack_directory_writes_idempotently_and_prunes_stale_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "world" / "datapacks" / "sample_pack"
            payload = {
                "pack.mcmeta": b'{"pack": {"pack_format": 15, "description": "test"}}\n',
                "data/sample/recipes/a.json": b'{"type": "minecraft:crafting_shapeless"}\n',
            }

            # Dry-run writes nothing
            changed, unchanged, pruned = sync_datapack_directory(target, payload, dry_run=True)
            self.assertEqual((changed, unchanged, pruned), (2, 0, 0))
            self.assertFalse(target.exists())

            # Apply writes files
            changed, unchanged, pruned = sync_datapack_directory(target, payload, dry_run=False)
            self.assertEqual((changed, unchanged, pruned), (2, 0, 0))
            self.assertTrue((target / "pack.mcmeta").is_file())
            self.assertEqual(
                stat.S_IMODE((target / "pack.mcmeta").stat().st_mode),
                0o664,
            )

            # Second apply is fully idempotent
            changed, unchanged, pruned = sync_datapack_directory(target, payload, dry_run=False)
            self.assertEqual((changed, unchanged, pruned), (0, 2, 0))

            # Add stale file in nested subdir and re-sync
            stale = target / "data" / "sample" / "old_dir" / "ghost.json"
            stale.parent.mkdir(parents=True, exist_ok=True)
            stale.write_text("{}", encoding="utf-8")

            changed, unchanged, pruned = sync_datapack_directory(target, payload, dry_run=True)
            self.assertEqual((changed, unchanged, pruned), (0, 2, 1))
            self.assertTrue(stale.exists())

            changed, unchanged, pruned = sync_datapack_directory(target, payload, dry_run=False)
            self.assertEqual((changed, unchanged, pruned), (0, 2, 1))
            self.assertFalse(stale.exists())
            self.assertFalse(stale.parent.exists())

    def test_sync_datapack_directory_refuses_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            real = root / "real"
            real.mkdir()
            link = root / "link_pack"
            os.symlink(real, link)

            with self.assertRaises(ValueError):
                sync_datapack_directory(link, {"pack.mcmeta": b"{}"}, dry_run=False)

    def test_check_forbidden_entries_catches_symlinks_and_archives(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "bad.zip").write_bytes(b"PK")
            os.symlink(root / "bad.zip", root / "alias.json")

            errors = check_forbidden_entries(root)
            self.assertTrue(any("bad.zip" in err for err in errors))
            self.assertTrue(any("Symlinks are forbidden" in err for err in errors))

    def test_resolve_world_datapacks_dir_validates_world_name(self) -> None:
        base = Path("/data")
        self.assertEqual(
            resolve_world_datapacks_dir(base, world_name="custom_world"),
            Path("/data/custom_world/datapacks"),
        )
        with self.assertRaises(ValueError):
            resolve_world_datapacks_dir(base, world_name="../escape")


if __name__ == "__main__":
    unittest.main()
