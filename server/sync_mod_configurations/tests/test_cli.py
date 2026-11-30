"""Unit tests for `sync_mod_configurations/cli.py` and `python3 -m sync_mod_configurations` entrypoint."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from sync_mod_configurations import cli  # noqa: E402


class SyncModConfigurationsCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mods_dir = self.root / "mods"
        self.data_dir = self.root / "data"
        self.data_mods_dir = self.data_dir / "mods"
        self.mods_dir.mkdir(parents=True)
        self.data_mods_dir.mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _create_mod_sync(self, slug: str, code: str) -> Path:
        mod_dir = self.mods_dir / slug
        mod_dir.mkdir(parents=True, exist_ok=True)
        script = mod_dir / "sync.py"
        script.write_text(textwrap.dedent(code), encoding="utf-8")
        return script

    def _create_mod_jar(self, jar_name: str, *mod_ids: str) -> Path:
        jar_path = self.data_mods_dir / jar_name
        with zipfile.ZipFile(jar_path, "w") as zf:
            zf.writestr("META-INF/mods.toml", "".join(f'[[mods]]\nmodId="{m}"\n' for m in mod_ids))
        return jar_path

    def test_parse_args(self) -> None:
        args = cli.parse_args(["--dry-run", "--data-dir", "/srv/data", "--mod", "create"])
        self.assertTrue(args.dry_run)
        self.assertEqual(args.data_dir, "/srv/data")
        self.assertEqual(args.mod_slug, "create")

    def test_missing_targeted_mod_returns_error(self) -> None:
        rc = cli.main(["--mod", "nonexistent"], mods_dir=self.mods_dir, server_root=self.root)
        self.assertEqual(rc, 1)

    def test_omits_undelivered_mods_and_runs_delivered_mods(self) -> None:
        alpha_marker = self.root / "alpha.txt"
        gamma_marker = self.root / "gamma.txt"
        self._create_mod_jar("JustEnoughResources.jar", "jeresources")
        self._create_mod_sync(
            "jeresources",
            f"from pathlib import Path\nPath({str(alpha_marker)!r}).write_text('ran', encoding='utf-8')\n",
        )
        self._create_mod_sync(
            "gamma",
            f"from pathlib import Path\nPath({str(gamma_marker)!r}).write_text('ran', encoding='utf-8')\n",
        )

        rc = cli.main(["--data-dir", str(self.data_dir)], mods_dir=self.mods_dir, server_root=self.root)
        self.assertEqual(rc, 0)
        self.assertTrue(alpha_marker.is_file())
        self.assertFalse(gamma_marker.exists())

    def test_omits_all_when_no_mods_delivered(self) -> None:
        marker = self.root / "alpha.txt"
        self._create_mod_sync(
            "alpha",
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('ran', encoding='utf-8')\n",
        )
        rc = cli.main([], mods_dir=self.mods_dir, server_root=self.root)
        self.assertEqual(rc, 0)
        self.assertFalse(marker.exists())

    def test_forwards_dry_run_and_data_dir_and_fails_fast(self) -> None:
        marker = self.root / "marker.txt"
        self._create_mod_jar("alpha.jar", "alpha")
        self._create_mod_jar("beta.jar", "beta")
        self._create_mod_sync(
            "alpha",
            f"""\
            import os
            import sys
            from pathlib import Path
            Path({str(marker)!r}).write_text(
                f"{{' '.join(sys.argv[1:])}}|{{os.environ.get('MC_DATA_DIR', '')}}",
                encoding="utf-8",
            )
            """,
        )
        rc = cli.main(
            ["--dry-run", "--data-dir", str(self.data_dir), "--mod", "alpha"],
            mods_dir=self.mods_dir,
            server_root=self.root,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(marker.read_text(encoding="utf-8"), f"--dry-run|{self.data_dir}")

        beta_marker = self.root / "beta_ran.txt"
        self._create_mod_sync("alpha", "import sys; sys.exit(2)\n")
        self._create_mod_sync(
            "beta",
            f"from pathlib import Path\nPath({str(beta_marker)!r}).write_text('ran', encoding='utf-8')\n",
        )
        self.assertEqual(cli.main([], mods_dir=self.mods_dir, server_root=self.root), 2)
        self.assertFalse(beta_marker.exists())

    def test_module_entrypoint_help(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SERVER_DIR)
        proc = subprocess.run(
            [sys.executable, "-m", "sync_mod_configurations", "--help"],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)


if __name__ == "__main__":
    unittest.main()
