"""Unit tests for `sync_mod_configurations/discovery.py`."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mod_configurations import discovery  # noqa: E402


class SyncModConfigurationsDiscoveryTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mods_dir = self.root / "mods"
        self.data_mods_dir = self.root / "data" / "mods"
        self.mods_dir.mkdir(parents=True)
        self.data_mods_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_jar(
        self,
        jar_name: str,
        *mod_ids: str,
        nested_jars: dict[str, tuple[str, ...]] | None = None,
    ) -> Path:
        jar_path = self.data_mods_dir / jar_name
        with zipfile.ZipFile(jar_path, "w") as zf:
            if mod_ids:
                zf.writestr("META-INF/mods.toml", "".join(f'[[mods]]\nmodId="{m}"\n' for m in mod_ids))
            for nested_name, nested_ids in (nested_jars or {}).items():
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as nested_zf:
                    nested_zf.writestr("META-INF/mods.toml", "".join(f'[[mods]]\nmodId="{m}"\n' for m in nested_ids))
                zf.writestr(f"META-INF/jarjar/{nested_name}", buf.getvalue())
        return jar_path

    def _write_slice(self, slug: str, manifest: str) -> Path:
        slice_dir = self.mods_dir / slug
        slice_dir.mkdir()
        (slice_dir / "slice.toml").write_text(manifest, encoding="utf-8")
        script = slice_dir / "sync.py"
        script.write_text("", encoding="utf-8")
        return script

    def test_slice_toml_mod_id_overrides_folder_name(self) -> None:
        script = self._write_slice("alias", 'mod_id = "real_mod"\n')

        selected, omitted = discovery.filter_scripts_for_delivered_mods([script], {"real_mod"})

        self.assertEqual((selected, omitted), ([script], []))

    def test_slice_toml_without_mod_id_is_rejected(self) -> None:
        script = self._write_slice("alias", "")

        with self.assertRaisesRegex(ValueError, "mod_id"):
            discovery.filter_scripts_for_delivered_mods([script], {"alias"})

    def test_extract_mod_ids_from_jar_handles_top_level_nested_and_corrupt(self) -> None:
        jar = self._write_jar(
            "create-1.20.1.jar",
            "Create",
            nested_jars={"flywheel.jar": ("Flywheel",)},
        )
        self.assertEqual(discovery.extract_mod_ids_from_jar(jar), {"create", "flywheel"})

        plain = self._write_jar("kotlinforforge.jar")
        self.assertEqual(discovery.extract_mod_ids_from_jar(plain), set())

        corrupt = self.data_mods_dir / "broken.jar"
        corrupt.write_bytes(b"not-a-zip")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(discovery.extract_mod_ids_from_jar(corrupt), set())
        self.assertIn("Skipping mod metadata inspection", stderr.getvalue())

    def test_discover_delivered_mod_ids_ignores_symlinks_and_non_jars(self) -> None:
        self.assertEqual(discovery.discover_delivered_mod_ids(self.root / "missing"), set())

        real_jar = self._write_jar("JustEnoughResources.jar", "jeresources")
        (self.data_mods_dir / "notes.txt").write_text("ignore", encoding="utf-8")
        (self.data_mods_dir / "link.jar").symlink_to(real_jar)

        self.assertEqual(discovery.discover_delivered_mod_ids(self.data_mods_dir), {"jeresources"})

    def test_discover_sync_scripts_and_filter_for_delivered_mods(self) -> None:
        for slug in ("beta", "alpha"):
            mod_dir = self.mods_dir / slug
            mod_dir.mkdir(parents=True)
            (mod_dir / "sync.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")

        scripts = discovery.discover_sync_scripts(None, mods_dir=self.mods_dir, server_root=self.root)
        self.assertEqual([s.parent.name for s in scripts], ["alpha", "beta"])

        selected, omitted = discovery.filter_scripts_for_delivered_mods(scripts, {"Alpha".lower()})
        self.assertEqual([s.parent.name for s in selected], ["alpha"])
        self.assertEqual(omitted, ["beta"])

        with self.assertRaises(FileNotFoundError):
            discovery.discover_sync_scripts("missing", mods_dir=self.mods_dir, server_root=self.root)


if __name__ == "__main__":
    unittest.main()
