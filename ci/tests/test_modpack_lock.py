"""Unit and integration tests for ci/modpack_lock/ backed by local assets/."""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci import modpack_lock  # noqa: E402
from ci.modpack_lock import sources  # noqa: E402


class ModpackLockTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.assets_dir = self.root / "assets"
        self.modpack_dir = self.root / "modpack"
        for cat in modpack_lock.ALL_CATEGORIES:
            (self.assets_dir / cat).mkdir(parents=True)
            (self.modpack_dir / cat).mkdir(parents=True)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    @staticmethod
    def _sample_entry(
        *,
        category: str = "client-only",
        filename: str = "iris.jar",
        payload: bytes = b"iris-bytes",
    ) -> dict[str, object]:
        return {
            "category": category,
            "filename": filename,
            "sha256": hashlib.sha256(payload).hexdigest(),
            "size": len(payload),
        }

    def test_validate_lock_data_rejects_invalid_entries_and_duplicates(self) -> None:
        valid = {"schema_version": 1, "mods": [self._sample_entry()]}
        lock = modpack_lock.validate_lock_data(valid)
        self.assertEqual(len(lock.mods), 1)

        bad_cases: list[tuple[str, dict[str, object]]] = [
            ("wrong schema version", {"schema_version": 2, "mods": []}),
            ("bad category", {"schema_version": 1, "mods": [self._sample_entry(category="other")]}),
            ("traversal filename", {"schema_version": 1, "mods": [self._sample_entry(filename="../evil.jar")]}),
            ("bad sha256", {"schema_version": 1, "mods": [{**self._sample_entry(), "sha256": "not-hex"}]}),
            ("negative size", {"schema_version": 1, "mods": [{**self._sample_entry(), "size": -1}]}),
            (
                "duplicate server filename",
                {
                    "schema_version": 1,
                    "mods": [
                        self._sample_entry(category="server-client", filename="dup.jar"),
                        self._sample_entry(category="server-only", filename="dup.jar"),
                    ],
                },
            ),
        ]
        for label, bad in bad_cases:
            with self.subTest(case=label), self.assertRaises(ValueError):
                modpack_lock.validate_lock_data(bad)

    def test_diff_lock_categories_detects_changed_categories_only(self) -> None:
        old_lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(category="client-only", filename="iris.jar", payload=b"iris-v1"),
                    self._sample_entry(category="server-client", filename="create.jar", payload=b"create-v1"),
                ],
            }
        )
        new_lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(category="client-only", filename="iris.jar", payload=b"iris-v2"),
                    self._sample_entry(category="server-client", filename="create.jar", payload=b"create-v1"),
                ],
            }
        )
        self.assertEqual(modpack_lock.diff_lock_categories(old_lock, new_lock), {"client-only"})

    def test_generate_lockfile_and_stage_assets_from_local_dir(self) -> None:
        local_dir = self.root / "local-modpack"
        (local_dir / "server-client").mkdir(parents=True)
        (local_dir / "client-only").mkdir(parents=True)
        (local_dir / "server-client" / "create.jar").write_bytes(b"create-bytes")
        (local_dir / "client-only" / "iris.jar").write_bytes(b"iris-bytes")
        (self.assets_dir / "server-only" / "removed.jar").write_bytes(b"stale-asset")

        staged, removed, unchanged = modpack_lock.stage_assets_from_dir(local_dir, self.assets_dir)
        self.assertEqual((staged, removed, unchanged), (2, 1, 0))
        self.assertFalse((self.assets_dir / "server-only" / "removed.jar").exists())

        lock = modpack_lock.generate_lockfile(self.assets_dir)
        self.assertEqual([(m.category, m.filename) for m in lock.mods], [
            ("server-client", "create.jar"),
            ("client-only", "iris.jar"),
        ])
        self.assertEqual(lock.mods[0].sha256, hashlib.sha256(b"create-bytes").hexdigest())

    def test_sync_modpack_from_lock_copies_from_assets_skips_matching_and_prunes_stale(self) -> None:
        create_bytes = b"create-v2"
        custom_bytes = b"custom-mod-payload"
        cached_bytes = b"cached-iris"

        (self.assets_dir / "client-only" / "iris.jar").write_bytes(cached_bytes)
        (self.assets_dir / "server-client" / "create.jar").write_bytes(create_bytes)
        (self.assets_dir / "server-only" / "custom.jar").write_bytes(custom_bytes)

        (self.modpack_dir / "client-only" / "iris.jar").write_bytes(cached_bytes)
        (self.modpack_dir / "client-only" / ".gitkeep").write_text("", encoding="utf-8")
        (self.modpack_dir / "server-client" / "stale.jar").write_bytes(b"stale")

        lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [
                    self._sample_entry(category="client-only", filename="iris.jar", payload=cached_bytes),
                    self._sample_entry(category="server-client", filename="create.jar", payload=create_bytes),
                    self._sample_entry(category="server-only", filename="custom.jar", payload=custom_bytes),
                ],
            }
        )

        changed_cats, updated, removed, unchanged = modpack_lock.sync_modpack_from_lock(
            lock,
            self.modpack_dir,
            self.assets_dir,
        )

        self.assertEqual(changed_cats, {"server-client", "server-only"})
        self.assertEqual((updated, removed, unchanged), (2, 1, 1))
        self.assertTrue((self.modpack_dir / "client-only" / ".gitkeep").is_file())
        self.assertFalse((self.modpack_dir / "server-client" / "stale.jar").exists())
        self.assertEqual((self.modpack_dir / "server-client" / "create.jar").read_bytes(), create_bytes)
        self.assertEqual((self.modpack_dir / "server-only" / "custom.jar").read_bytes(), custom_bytes)
        self.assertEqual(stat.S_IMODE((self.modpack_dir / "server-only" / "custom.jar").stat().st_mode), 0o644)

    def test_sync_rejects_missing_asset_digest_mismatch_and_symlinks(self) -> None:
        expected = b"expected-bytes"
        dst = self.modpack_dir / "client-only" / "iris.jar"
        dst.write_bytes(b"original")

        src = self.assets_dir / "client-only" / "iris.jar"
        src.write_bytes(b"corrupted")

        lock = modpack_lock.validate_lock_data(
            {
                "schema_version": 1,
                "mods": [self._sample_entry(category="client-only", filename="iris.jar", payload=expected)],
            }
        )
        with self.assertRaisesRegex(ValueError, "Digest mismatch"):
            modpack_lock.sync_modpack_from_lock(lock, self.modpack_dir, self.assets_dir)
        self.assertEqual(dst.read_bytes(), b"original")

        src.unlink()
        with self.assertRaises(FileNotFoundError):
            modpack_lock.sync_modpack_from_lock(lock, self.modpack_dir, self.assets_dir)

        target = self.root / "outside.jar"
        target.write_bytes(expected)
        os.symlink(target, src)
        with self.assertRaisesRegex(ValueError, "Symlinked"):
            modpack_lock.sync_modpack_from_lock(lock, self.modpack_dir, self.assets_dir)

    def test_atomic_copy_verified_jar_preserves_target_on_digest_mismatch(self) -> None:
        src = self.assets_dir / "client-only" / "iris.jar"
        dst = self.modpack_dir / "client-only" / "iris.jar"
        src.write_bytes(b"bad-bytes!")
        dst.write_bytes(b"original")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            sources.atomic_copy_verified_jar(
                src,
                dst,
                expected_sha256=hashlib.sha256(b"good-byte!").hexdigest(),
                expected_size=10,
            )
        self.assertEqual(dst.read_bytes(), b"original")

    def test_cli_generate_check_and_sync_dry_run_with_reload(self) -> None:
        local_dir = self.root / "local-modpack"
        (local_dir / "client-only").mkdir(parents=True)
        payload = b"client-mod-v1"
        (local_dir / "client-only" / "iris.jar").write_bytes(payload)
        lock_file = self.root / "modpack.lock.json"

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(
                modpack_lock.main(["check", "--lock", str(self.root / "missing.lock.json"), "--if-present"]),
                0,
            )
            self.assertEqual(
                modpack_lock.main(
                    [
                        "generate",
                        "--from-dir",
                        str(local_dir),
                        "--assets-dir",
                        str(self.assets_dir),
                        "--lock",
                        str(lock_file),
                    ]
                ),
                0,
            )
            self.assertEqual(modpack_lock.main(["check", "--lock", str(lock_file)]), 0)
            self.assertEqual(
                modpack_lock.main(
                    [
                        "sync",
                        "--lock",
                        str(lock_file),
                        "--modpack-dir",
                        str(self.modpack_dir),
                        "--assets-dir",
                        str(self.assets_dir),
                        "--dry-run",
                        "--reload",
                    ]
                ),
                0,
            )
        out = stdout.getvalue()
        self.assertIn("Staging asset (client-only): iris.jar", out)
        self.assertIn("[OK]", out)
        self.assertIn("[DRY-RUN] Would POST", out)
        self.assertTrue((self.assets_dir / "client-only" / "iris.jar").is_file())
        self.assertFalse((self.modpack_dir / "client-only" / "iris.jar").exists())


if __name__ == "__main__":
    unittest.main()
