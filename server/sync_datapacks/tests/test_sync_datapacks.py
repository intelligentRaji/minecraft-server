"""Unit tests for the global datapack sync runner (`server/sync_datapacks/`)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parents[2]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_datapacks import cli, discovery, paths, state  # noqa: E402


def _write_fake_mod_jar(mods_dir: Path, filename: str, mod_id: str) -> None:
    mods_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(mods_dir / filename, "w") as zf:
        zf.writestr("META-INF/mods.toml", f'[[mods]]\nmodId="{mod_id}"\n')


def _write_fake_datapack_slice(
    datapacks_dir: Path,
    slug: str,
    *,
    required_mods: list[str],
    exit_code: int = 0,
) -> Path:
    dp_dir = datapacks_dir / slug
    dp_dir.mkdir(parents=True, exist_ok=True)
    mods_toml_list = ", ".join(f'"{m}"' for m in required_mods)
    (dp_dir / "manifest.toml").write_text(
        f'slug = "{slug}"\n'
        f'description = "Fake {slug}"\n'
        "pack_format = 15\n"
        'mode = "static"\n'
        f"required_mods = [{mods_toml_list}]\n"
        'reload_scope = "reload"\n',
        encoding="utf-8",
    )
    script = dp_dir / "sync.py"
    script.write_text(
        "from __future__ import annotations\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "dry_run = '--dry-run' in sys.argv\n"
        "data_dir = Path(os.environ['MC_DATA_DIR'])\n"
        f"if {exit_code} != 0:\n"
        f"    sys.exit({exit_code})\n"
        "if not dry_run:\n"
        f"    target = data_dir / 'world' / 'datapacks' / '{slug}'\n"
        "    target.mkdir(parents=True, exist_ok=True)\n"
        "    (target / 'pack.mcmeta').write_text('{\"pack\":{\"pack_format\":15,\"description\":\"ok\"}}')\n",
        encoding="utf-8",
    )
    return dp_dir


class TestSyncDatapacks(unittest.TestCase):
    """Verify discovery, mod-gating, fail-fast, state ledger, and safe pruning."""

    def test_discovery_skips_private_bridge_dir_and_validates_slug_lookup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dp_dir = Path(tmp) / "datapacks"
            (dp_dir / "_bridge").mkdir(parents=True)
            (dp_dir / "_bridge" / "sync.py").write_text("# ignored\n", encoding="utf-8")
            _write_fake_datapack_slice(dp_dir, "alpha", required_mods=[])

            scripts = discovery.discover_sync_scripts(None, datapacks_dir=dp_dir)
            self.assertEqual([s.parent.name for s in scripts], ["alpha"])

            with self.assertRaises(FileNotFoundError):
                discovery.discover_sync_scripts("_bridge", datapacks_dir=dp_dir)

            with self.assertRaises(FileNotFoundError):
                discovery.discover_sync_scripts("nonexistent", datapacks_dir=dp_dir)

    def test_sync_gates_by_required_mods_and_prunes_removed_managed_packs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dp_dir = root / "datapacks"
            data_dir = root / "data"
            mods_dir = data_dir / "mods"
            world_dp_dir = data_dir / "world" / "datapacks"

            _write_fake_mod_jar(mods_dir, "twilight.jar", "twilightforest")
            _write_fake_datapack_slice(dp_dir, "vanilla_tweaks", required_mods=[])
            _write_fake_datapack_slice(dp_dir, "tf_pack", required_mods=["twilightforest"])
            _write_fake_datapack_slice(dp_dir, "create_pack", required_mods=["create"])

            # Create an unmanaged manual datapack that must never be pruned
            manual_pack = world_dp_dir / "manual_admin_pack"
            manual_pack.mkdir(parents=True)
            (manual_pack / "pack.mcmeta").write_text("{}", encoding="utf-8")

            # Dry-run writes nothing
            rc = cli.main(
                ["--dry-run", "--data-dir", str(data_dir)],
                datapacks_dir=dp_dir,
                server_root=root,
            )
            self.assertEqual(rc, 0)
            self.assertFalse((world_dp_dir / "tf_pack").exists())
            self.assertFalse(paths.resolve_state_file(data_dir).exists())

            # Full sync places vanilla_tweaks and tf_pack, omits create_pack
            rc = cli.main(
                ["--data-dir", str(data_dir)],
                datapacks_dir=dp_dir,
                server_root=root,
            )
            self.assertEqual(rc, 0)
            self.assertTrue((world_dp_dir / "vanilla_tweaks" / "pack.mcmeta").is_file())
            self.assertTrue((world_dp_dir / "tf_pack" / "pack.mcmeta").is_file())
            self.assertFalse((world_dp_dir / "create_pack").exists())
            self.assertTrue((manual_pack / "pack.mcmeta").is_file())

            managed = state.load_managed_slugs(paths.resolve_state_file(data_dir))
            self.assertEqual(managed, {"vanilla_tweaks", "tf_pack"})

            # Removing twilightforest jar causes tf_pack to be omitted AND pruned,
            # while manual_admin_pack stays untouched
            (mods_dir / "twilight.jar").unlink()
            rc = cli.main(
                ["--data-dir", str(data_dir)],
                datapacks_dir=dp_dir,
                server_root=root,
            )
            self.assertEqual(rc, 0)
            self.assertFalse((world_dp_dir / "tf_pack").exists())
            self.assertTrue((world_dp_dir / "vanilla_tweaks" / "pack.mcmeta").is_file())
            self.assertTrue((manual_pack / "pack.mcmeta").is_file())

            managed_after = state.load_managed_slugs(paths.resolve_state_file(data_dir))
            self.assertEqual(managed_after, {"vanilla_tweaks"})

    def test_single_datapack_flag_does_not_prune_other_managed_packs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dp_dir = root / "datapacks"
            data_dir = root / "data"
            _write_fake_datapack_slice(dp_dir, "pack_a", required_mods=[])
            _write_fake_datapack_slice(dp_dir, "pack_b", required_mods=[])

            self.assertEqual(
                cli.main(["--data-dir", str(data_dir)], datapacks_dir=dp_dir, server_root=root),
                0,
            )
            self.assertEqual(
                cli.main(
                    ["--datapack", "pack_a", "--data-dir", str(data_dir)],
                    datapacks_dir=dp_dir,
                    server_root=root,
                ),
                0,
            )
            self.assertTrue((data_dir / "world" / "datapacks" / "pack_b" / "pack.mcmeta").is_file())
            self.assertEqual(
                state.load_managed_slugs(paths.resolve_state_file(data_dir)),
                {"pack_a", "pack_b"},
            )

    def test_fail_fast_on_child_error_and_corrupt_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dp_dir = root / "datapacks"
            data_dir = root / "data"
            _write_fake_datapack_slice(dp_dir, "broken_pack", required_mods=[], exit_code=2)

            rc = cli.main(["--data-dir", str(data_dir)], datapacks_dir=dp_dir, server_root=root)
            self.assertEqual(rc, 2)
            self.assertFalse(paths.resolve_state_file(data_dir).exists())

            # Corrupt state ledger fails fast
            state_file = paths.resolve_state_file(data_dir)
            state_file.parent.mkdir(parents=True, exist_ok=True)
            state_file.write_text(json.dumps({"schema_version": 99}), encoding="utf-8")
            rc = cli.main(["--data-dir", str(data_dir)], datapacks_dir=dp_dir, server_root=root)
            self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
