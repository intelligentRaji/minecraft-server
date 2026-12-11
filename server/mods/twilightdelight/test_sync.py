#!/usr/bin/env python3
"""Unit and integration tests for mods/twilightdelight/sync.py."""

from __future__ import annotations

import copy
import importlib.util
import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from _bridge import SyncModuleProtocol

MOD_DIR = Path(__file__).resolve().parent
SYNC_SCRIPT = MOD_DIR / "sync.py"

VALID_CONFIG: dict[str, object] = {
    "effectRange": 6,
    "auroraRange": 24,
    "richSoilTrials": 5,
}


def _format_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        items = ", ".join(_format_value(v) for v in value)
        return f"[{items}]"
    return repr(value)


def format_toml(config: dict[str, object]) -> str:
    """Serialize Twilight Delight top-level keys (and optional extra tables) into TOML."""
    lines: list[str] = []
    tables: list[tuple[str, dict[str, object]]] = []
    for key, value in config.items():
        if isinstance(value, dict):
            tables.append((key, cast("dict[str, object]", value)))
        else:
            lines.append(f"{key} = {_format_value(value)}")
    for section, values in tables:
        lines.append("")
        lines.append(f"[{section}]")
        for key, value in values.items():
            lines.append(f"{key} = {_format_value(value)}")
    lines.append("")
    return "\n".join(lines)


def load_sync_module() -> SyncModuleProtocol:
    spec = importlib.util.spec_from_file_location("twilightdelight_sync", SYNC_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {SYNC_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("SyncModuleProtocol", module)


class TwilightDelightSyncTest(unittest.TestCase):
    """Verify Twilight Delight config validation, invariants, secret guards, and atomic placement."""

    def setUp(self) -> None:
        self.sync = load_sync_module()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.configs_dir = self.root / "mods" / "twilightdelight" / "configs"
        self.data_dir = self.root / "data"

        shutil.copytree(MOD_DIR / "configs", self.configs_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.sync.CONFIGS_DIR = self.configs_dir
        self.sync.DATA_DIR = self.data_dir

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _config_path(self) -> Path:
        return self.configs_dir / "config" / "twilightdelight-common.toml"

    def _write_config(self, cfg: dict[str, object]) -> None:
        self._config_path().write_text(format_toml(cfg), encoding="utf-8")

    def test_committed_repo_configs_are_valid(self) -> None:
        """The real committed mods/twilightdelight/configs/ directory must pass pre-flight checks."""
        real_sync = load_sync_module()
        loaded = real_sync.validate_configs()
        self.assertEqual(set(loaded.keys()), {"config/twilightdelight-common.toml"})

    def test_initial_placement_mode_preservation_and_idempotency(self) -> None:
        """First run places the static file; second run is idempotent; updates preserve target mode."""
        buf1 = io.StringIO()
        with redirect_stdout(buf1):
            rc1 = self.sync.main([])
        self.assertEqual(rc1, 0)
        self.assertIn("1 changed, 0 unchanged", buf1.getvalue())

        target = self.data_dir / "config" / "twilightdelight-common.toml"
        self.assertTrue(target.is_file(), "Missing twilightdelight-common.toml in data/config/")

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = self.sync.main([])
        self.assertEqual(rc2, 0)
        self.assertIn("0 changed, 1 unchanged", buf2.getvalue())

        os.chmod(target, 0o600)

        updated = copy.deepcopy(VALID_CONFIG)
        updated["effectRange"] = 10
        self._write_config(updated)

        buf3 = io.StringIO()
        with redirect_stdout(buf3):
            rc3 = self.sync.main([])
        self.assertEqual(rc3, 0)
        self.assertIn("1 changed, 0 unchanged", buf3.getvalue())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertIn("effectRange = 10", target.read_text(encoding="utf-8"))

        buf4 = io.StringIO()
        with redirect_stdout(buf4):
            rc4 = self.sync.main([])
        self.assertEqual(rc4, 0)
        self.assertIn("0 changed, 1 unchanged", buf4.getvalue())

    def test_dry_run_does_not_write_files(self) -> None:
        """--dry-run validates and previews without creating or modifying files in DATA_DIR."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.sync.main(["--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("DRY-RUN: 1 changed, 0 unchanged", buf.getvalue())
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_forbidden_files_dirs_and_symlinks_rejected(self) -> None:
        """Forbidden runtime directories, archive/runtime suffixes, and symlinks must fail validation."""
        for forbidden_dir in ("logs", "world", "mods"):
            dpath = self.configs_dir / forbidden_dir
            dpath.mkdir()
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_configs()
            self.assertIn(
                f"Forbidden file/directory present in configs/: {forbidden_dir}",
                str(ctx.exception),
            )
            dpath.rmdir()

        for suffix_file in ("mod.jar", "state.db", "cache.sqlite", "latest.log", "world.gz", "backup.zip"):
            fpath = self.configs_dir / suffix_file
            fpath.write_bytes(b"artifact")
            with self.assertRaises(ValueError) as ctx_file:
                self.sync.validate_configs()
            self.assertIn(
                f"Forbidden archive/runtime file present in configs/: {suffix_file}",
                str(ctx_file.exception),
            )
            fpath.unlink()

        link_path = self.configs_dir / "symlink.toml"
        link_path.symlink_to(self._config_path())
        with self.assertRaises(ValueError) as ctx_link:
            self.sync.validate_configs()
        self.assertIn("Symlinks are forbidden in configs/: symlink.toml", str(ctx_link.exception))
        link_path.unlink()

    def test_missing_and_unexpected_files_rejected(self) -> None:
        """Missing expected files or unexpected files in configs/ must fail validation."""
        unexpected = self.configs_dir / "unexpected.toml"
        unexpected.write_text('foo = "bar"\n', encoding="utf-8")
        with self.assertRaises(ValueError) as ctx:
            self.sync.validate_configs()
        self.assertIn("Unexpected files in configs/: unexpected.toml", str(ctx.exception))
        unexpected.unlink()

        self._config_path().unlink()
        with self.assertRaises(ValueError) as ctx_missing:
            self.sync.validate_configs()
        self.assertIn(
            "Missing expected config files in configs/: config/twilightdelight-common.toml",
            str(ctx_missing.exception),
        )

    def test_invalid_toml_and_key_structure_rejected(self) -> None:
        """Invalid TOML, missing keys, and unexpected keys/tables must raise ValueError."""
        self._config_path().write_text("effectRange = [broken\n", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx_toml:
            self.sync.validate_configs()
        self.assertIn("invalid TOML", str(ctx_toml.exception))

        for key in ("effectRange", "auroraRange", "richSoilTrials"):
            missing_key = copy.deepcopy(VALID_CONFIG)
            del missing_key[key]
            self._write_config(missing_key)
            with self.assertRaisesRegex(ValueError, rf"\[{key}\]:.*Field required"):
                self.sync.validate_configs()

        extra_key = copy.deepcopy(VALID_CONFIG)
        extra_key["unknownRange"] = 3
        self._write_config(extra_key)
        with self.assertRaisesRegex(ValueError, r"\[unknownRange\]:.*Extra inputs are not permitted"):
            self.sync.validate_configs()

        extra_section = copy.deepcopy(VALID_CONFIG)
        extra_section["client"] = {"fancy": True}
        self._write_config(extra_section)
        with self.assertRaisesRegex(ValueError, r"\[client\]:.*Extra inputs are not permitted"):
            self.sync.validate_configs()

    def test_type_and_range_invariants_enforced(self) -> None:
        """ForgeConfigSpec ranges (0..128, 0..32) accept boundaries and reject out-of-range or non-int values."""
        boundaries = copy.deepcopy(VALID_CONFIG)
        boundaries.update({"effectRange": 0, "auroraRange": 128, "richSoilTrials": 32})
        self._write_config(boundaries)
        self.sync.validate_configs()

        swapped_boundaries = copy.deepcopy(VALID_CONFIG)
        swapped_boundaries.update({"effectRange": 128, "auroraRange": 0, "richSoilTrials": 0})
        self._write_config(swapped_boundaries)
        self.sync.validate_configs()

        for field_name, bad_val, pattern in (
            ("effectRange", -1, "greater than or equal to 0"),
            ("effectRange", 129, "less than or equal to 128"),
            ("auroraRange", 129, "less than or equal to 128"),
            ("richSoilTrials", -1, "greater than or equal to 0"),
            ("richSoilTrials", 33, "less than or equal to 32"),
            ("effectRange", True, "valid integer"),
            ("auroraRange", 6.5, "valid integer"),
            ("richSoilTrials", "5", "valid integer"),
        ):
            bad = copy.deepcopy(VALID_CONFIG)
            bad[field_name] = bad_val
            self._write_config(bad)
            with self.assertRaisesRegex(ValueError, rf"\[{field_name}\]:.*{pattern}"):
                self.sync.validate_configs()

    def test_secret_guards_reject_credentials(self) -> None:
        """Secret patterns or credential keys in configs/ must fail validation."""
        with_webhook = copy.deepcopy(VALID_CONFIG)
        with_webhook["secret"] = "https://discord.com/api/webhooks/123456789/abcdef_token"
        self._write_config(with_webhook)
        with self.assertRaises(ValueError) as ctx:
            self.sync.validate_configs()
        msg = str(ctx.exception)
        self.assertIn("Discord Webhook URL", msg)
        self.assertIn("non-empty secret key 'secret'", msg)


if __name__ == "__main__":
    unittest.main()
