#!/usr/bin/env python3
"""Unit and integration tests for mods/mcissuereporter/sync.py."""

from __future__ import annotations

import importlib.util
import io
import os
import shutil
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from _bridge import SyncModuleProtocol

MOD_DIR = Path(__file__).resolve().parent
SYNC_SCRIPT = MOD_DIR / "sync.py"
CONFIG_FILENAME = "mcissuereporter-common.toml"


def load_sync_module() -> SyncModuleProtocol:
    spec = importlib.util.spec_from_file_location("mcissuereporter_sync", SYNC_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load {SYNC_SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast("SyncModuleProtocol", module)


def render_common_toml(
    *,
    timeout_ms: object = 15000,
    include_coordinates: object = False,
    min_message_length: object = 10,
    max_message_length: object = 500,
    extra_sidecar_lines: str = "",
    extra_reporting_lines: str = "",
    extra_root_lines: str = "",
) -> str:
    """Build a test `mcissuereporter-common.toml` document with customizable TOML literals."""

    def _toml_literal(value: object) -> str:
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, str):
            return f'"{value}"'
        return str(value)

    lines = []
    if extra_root_lines:
        lines.append(extra_root_lines)
    lines.extend([
        "[sidecar]",
        f"\ttimeoutMs = {_toml_literal(timeout_ms)}",
    ])
    if extra_sidecar_lines:
        lines.append(extra_sidecar_lines)
    lines.extend([
        "",
        "[reporting]",
        f"\tincludeCoordinates = {_toml_literal(include_coordinates)}",
        f"\tminMessageLength = {_toml_literal(min_message_length)}",
        f"\tmaxMessageLength = {_toml_literal(max_message_length)}",
    ])
    if extra_reporting_lines:
        lines.append(extra_reporting_lines)
    return "\n".join(lines) + "\n"


class McIssueReporterSyncTest(unittest.TestCase):
    """Verify MC Issue Reporter config validation, invariants, secret guards, and atomic placement."""

    def setUp(self) -> None:
        self.sync = load_sync_module()
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        self.configs_dir = self.root / "mods" / "mcissuereporter" / "configs"
        self.data_dir = self.root / "data"

        shutil.copytree(MOD_DIR / "configs", self.configs_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.sync.CONFIGS_DIR = self.configs_dir
        self.sync.DATA_DIR = self.data_dir

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def _config_path(self) -> Path:
        return self.configs_dir / CONFIG_FILENAME

    def test_committed_repo_configs_are_valid_with_privacy_default(self) -> None:
        """Committed configs pass validation and keep includeCoordinates = false for public repo privacy."""
        real_sync = load_sync_module()
        loaded = real_sync.validate_configs()
        self.assertEqual(set(loaded.keys()), {CONFIG_FILENAME})

        parsed = tomllib.loads(loaded[CONFIG_FILENAME].decode("utf-8"))
        self.assertEqual(parsed["sidecar"]["timeoutMs"], 15000)
        self.assertIs(parsed["reporting"]["includeCoordinates"], False)
        self.assertEqual(parsed["reporting"]["minMessageLength"], 10)
        self.assertEqual(parsed["reporting"]["maxMessageLength"], 500)

    def test_initial_placement_mode_preservation_and_idempotency(self) -> None:
        """First run places static config; second run is idempotent; updates preserve target file mode."""
        buf1 = io.StringIO()
        with redirect_stdout(buf1):
            rc1 = self.sync.main([])
        self.assertEqual(rc1, 0)
        self.assertIn("1 changed, 0 unchanged", buf1.getvalue())

        target = self.data_dir / "config" / CONFIG_FILENAME
        self.assertTrue(target.is_file(), "Missing mcissuereporter-common.toml in data/config/")

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = self.sync.main([])
        self.assertEqual(rc2, 0)
        self.assertIn("0 changed, 1 unchanged", buf2.getvalue())

        os.chmod(target, 0o600)

        self._config_path().write_text(
            render_common_toml(
                timeout_ms=20000,
                include_coordinates=True,
                min_message_length=15,
                max_message_length=800,
            ),
            encoding="utf-8",
        )

        buf3 = io.StringIO()
        with redirect_stdout(buf3):
            rc3 = self.sync.main([])
        self.assertEqual(rc3, 0)
        self.assertIn("1 changed, 0 unchanged", buf3.getvalue())
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertIn("timeoutMs = 20000", target.read_text(encoding="utf-8"))
        self.assertIn("includeCoordinates = true", target.read_text(encoding="utf-8"))

    def test_dry_run_does_not_write_files(self) -> None:
        """--dry-run validates and previews without creating or modifying files in DATA_DIR."""
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.sync.main(["--dry-run"])
        self.assertEqual(rc, 0)
        self.assertIn("DRY-RUN: 1 changed, 0 unchanged", buf.getvalue())
        self.assertEqual(list(self.data_dir.iterdir()), [])

    def test_forbidden_files_dirs_suffixes_and_symlinks_rejected(self) -> None:
        """Forbidden secret files, runtime directories, archive/runtime suffixes, and symlinks must fail."""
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

        for forbidden_file in (".env", ".env.local", ".env.prod", "secrets.toml", "secrets.json"):
            fpath = self.configs_dir / forbidden_file
            fpath.write_text("AI_SIDECAR_TOKEN=dummy\n", encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_configs()
            self.assertIn(
                f"Forbidden file/directory present in configs/: {forbidden_file}",
                str(ctx.exception),
            )
            fpath.unlink()

        for suffix_file in ("backup.zip", "world.tar.gz", "state.db", "mod.jar", "run.lock", "dump.log"):
            fpath = self.configs_dir / suffix_file
            fpath.write_bytes(b"artifact")
            with self.assertRaises(ValueError) as ctx_suffix:
                self.sync.validate_configs()
            self.assertIn(
                f"Forbidden archive/runtime file present in configs/: {suffix_file}",
                str(ctx_suffix.exception),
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
            f"Missing expected config files in configs/: {CONFIG_FILENAME}",
            str(ctx_missing.exception),
        )

    def test_invalid_toml_and_table_structure_rejected(self) -> None:
        """Malformed TOML, missing tables, unexpected tables, and missing/unexpected table keys must fail."""
        cfg = self._config_path()

        cfg.write_text("[sidecar\ntimeoutMs = 15000\n", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx_toml:
            self.sync.validate_configs()
        self.assertIn(f"{CONFIG_FILENAME}: invalid TOML", str(ctx_toml.exception))

        cfg.write_text("[sidecar]\ntimeoutMs = 15000\n", encoding="utf-8")
        with self.assertRaises(ValueError) as ctx_missing_table:
            self.sync.validate_configs()
        self.assertIn("missing required keys ['reporting']", str(ctx_missing_table.exception))
        self.assertIn("ForgeConfigSpec", str(ctx_missing_table.exception))

        cfg.write_text(
            render_common_toml(extra_root_lines='[extra]\nfoo = "bar"\n'),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_extra_table:
            self.sync.validate_configs()
        self.assertIn("unexpected keys ['extra']", str(ctx_extra_table.exception))

        cfg.write_text(
            render_common_toml(extra_sidecar_lines="\tretries = 3"),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_extra_sidecar:
            self.sync.validate_configs()
        self.assertIn("[sidecar]: unexpected keys ['retries']", str(ctx_extra_sidecar.exception))
        self.assertIn("container environment variables", str(ctx_extra_sidecar.exception))

        cfg.write_text(
            render_common_toml(extra_reporting_lines="\tcooldownSeconds = 30"),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_extra_reporting:
            self.sync.validate_configs()
        self.assertIn("[reporting]: unexpected keys ['cooldownSeconds']", str(ctx_extra_reporting.exception))

        cfg.write_text(
            "[sidecar]\n\n[reporting]\nincludeCoordinates = false\nminMessageLength = 10\n",
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_missing_keys:
            self.sync.validate_configs()
        err = str(ctx_missing_keys.exception)
        self.assertIn("[sidecar]: missing required keys ['timeoutMs']", err)
        self.assertIn("[reporting]: missing required keys ['maxMessageLength']", err)

    def test_timeout_ms_type_and_range_invariants(self) -> None:
        """sidecar.timeoutMs must be a strict int in 1000..60000 (inclusive)."""
        cfg = self._config_path()

        for valid_val in (1000, 15000, 60000):
            cfg.write_text(render_common_toml(timeout_ms=valid_val), encoding="utf-8")
            self.sync.validate_configs()

        for bad_val in (999, 60001, 0, -500, True, False, 15000.5, "15000"):
            cfg.write_text(render_common_toml(timeout_ms=bad_val), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                self.sync.validate_configs()
            self.assertIn("'sidecar.timeoutMs' must be an integer in 1000..60000", str(ctx.exception))
            self.assertIn("SidecarConfig", str(ctx.exception))

    def test_reporting_type_range_and_cross_field_invariants(self) -> None:
        """reporting fields must satisfy strict types, ForgeConfigSpec bounds, and min <= max."""
        cfg = self._config_path()

        for valid_kwargs in (
            {"include_coordinates": False, "min_message_length": 1, "max_message_length": 50},
            {"include_coordinates": True, "min_message_length": 50, "max_message_length": 50},
            {"include_coordinates": False, "min_message_length": 200, "max_message_length": 2000},
        ):
            cfg.write_text(render_common_toml(**valid_kwargs), encoding="utf-8")
            self.sync.validate_configs()

        for bad_bool in ("false", 0, 1):
            cfg.write_text(render_common_toml(include_coordinates=bad_bool), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_bool:
                self.sync.validate_configs()
            self.assertIn("'reporting.includeCoordinates' must be a boolean", str(ctx_bool.exception))
            self.assertIn("privacy toggle", str(ctx_bool.exception))

        for bad_min in (0, -1, 201, True, 10.5, "10"):
            cfg.write_text(render_common_toml(min_message_length=bad_min), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_min:
                self.sync.validate_configs()
            self.assertIn("'reporting.minMessageLength' must be an integer in 1..200", str(ctx_min.exception))

        for bad_max in (49, 0, 2001, False, 500.5, "500"):
            cfg.write_text(render_common_toml(max_message_length=bad_max), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx_max:
                self.sync.validate_configs()
            self.assertIn("'reporting.maxMessageLength' must be an integer in 50..2000", str(ctx_max.exception))

        cfg.write_text(
            render_common_toml(min_message_length=120, max_message_length=100),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_cross:
            self.sync.validate_configs()
        self.assertIn(
            "'reporting.minMessageLength' (120) must be <= 'reporting.maxMessageLength' (100)",
            str(ctx_cross.exception),
        )
        self.assertIn("IssueMessageValidator", str(ctx_cross.exception))

    def test_secret_guards_rejected(self) -> None:
        """Sidecar tokens/URLs, API keys, and raw secret patterns in TOML must fail validation."""
        cfg = self._config_path()

        for secret_key in (
            "token",
            "sidecarToken",
            "ai_sidecar_token",
            "ai_sidecar_url",
            "sidecarUrl",
            "bearerToken",
            "githubToken",
            "authToken",
            "gemini_api_key",
            "apiKey",
        ):
            cfg.write_text(
                render_common_toml(extra_sidecar_lines=f'\t{secret_key} = "super-secret-value"'),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError) as ctx_key:
                self.sync.validate_configs()
            self.assertIn(f"non-empty secret key 'sidecar.{secret_key}'", str(ctx_key.exception))

        cfg.write_text(
            render_common_toml(
                extra_root_lines="# https://discord.com/api/webhooks/123456789/abcdef-token\n"
            ),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_webhook:
            self.sync.validate_configs()
        self.assertIn("Discord Webhook URL", str(ctx_webhook.exception))

        cfg.write_text(
            render_common_toml(extra_root_lines="# -----BEGIN RSA PRIVATE KEY-----\n"),
            encoding="utf-8",
        )
        with self.assertRaises(ValueError) as ctx_pem:
            self.sync.validate_configs()
        self.assertIn("Private Key", str(ctx_pem.exception))


if __name__ == "__main__":
    unittest.main()
