"""Unit tests for ci.release_version."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ci import release_version
from ci.github_env import GitHubContext


class ReleaseVersionTests(unittest.TestCase):
    def _ctx(
        self,
        *,
        event_name: str = "push",
        ref: str = "refs/heads/main",
        ref_name: str = "main",
        payload: dict | None = None,
    ) -> GitHubContext:
        return GitHubContext(
            event_name=event_name,
            repository="org/minecraft-server",
            sha="deadbeef",
            ref=ref,
            ref_name=ref_name,
            base_ref="",
            output_path=None,
            event_payload=payload or {},
        )

    def test_tag_push_triggers_build_without_artifact_reuse(self) -> None:
        plan = release_version.resolve_release_plan(
            self._ctx(
                event_name="push",
                ref="refs/tags/client-v0.1.4",
                ref_name="client-v0.1.4",
            )
        )
        self.assertEqual(plan.app_version, "0.1.4")
        self.assertEqual(plan.tag_name, "client-v0.1.4")
        self.assertTrue(plan.should_release)
        self.assertEqual(plan.artifact_run_id, "")
        self.assertTrue(plan.needs_build)

    def test_main_push_promotes_verified_ci_run_and_skips_build(self) -> None:
        with (
            mock.patch.object(release_version, "read_client_version", return_value="0.1.4"),
            mock.patch.object(release_version, "tag_exists", return_value=False),
            mock.patch.object(release_version, "find_release_run", return_value="777"),
        ):
            plan = release_version.resolve_release_plan(self._ctx())
        self.assertTrue(plan.should_release)
        self.assertEqual(plan.artifact_run_id, "777")
        self.assertFalse(plan.needs_build)

    def test_main_push_with_existing_tag_skips_release_and_build(self) -> None:
        with (
            mock.patch.object(release_version, "read_client_version", return_value="0.1.3"),
            mock.patch.object(release_version, "tag_exists", return_value=True),
        ):
            plan = release_version.resolve_release_plan(self._ctx())
        self.assertFalse(plan.should_release)
        self.assertEqual(plan.artifact_run_id, "")
        self.assertFalse(plan.needs_build)

    def test_workflow_dispatch_without_publish_still_runs_build(self) -> None:
        with mock.patch.object(release_version, "read_client_version", return_value="0.1.3"):
            plan = release_version.resolve_release_plan(
                self._ctx(
                    event_name="workflow_dispatch",
                    payload={"inputs": {"publish_release": False}},
                )
            )
        self.assertFalse(plan.should_release)
        self.assertTrue(plan.needs_build)


class CheckClientVersionTests(unittest.TestCase):
    def _write_version_files(
        self,
        root: Path,
        *,
        pyproject_ver: str = "0.1.6",
        init_ver: str = "0.1.6",
        lock_ver: str = "0.1.6",
    ) -> tuple[Path, Path, Path]:
        pyproject = root / "pyproject.toml"
        init_file = root / "__init__.py"
        lock_file = root / "uv.lock"
        pyproject.write_text(
            f'[project]\nname = "modsync-client"\nversion = "{pyproject_ver}"\n',
            encoding="utf-8",
        )
        init_file.write_text(f'__version__ = "{init_ver}"\n', encoding="utf-8")
        lock_file.write_text(
            '[[package]]\nname = "modsync-client"\n'
            f'version = "{lock_ver}"\nsource = {{ editable = "." }}\n',
            encoding="utf-8",
        )
        return pyproject, init_file, lock_file

    def _pr_ctx(self) -> GitHubContext:
        return GitHubContext(
            event_name="pull_request",
            repository="org/minecraft-server",
            sha="deadbeef",
            ref="refs/pull/42/merge",
            ref_name="42/merge",
            base_ref="develop",
            output_path=None,
            event_payload={},
        )

    def test_passes_when_versions_match_and_new_tag_does_not_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pyproject, init_file, lock_file = self._write_version_files(Path(tmp))
            with (
                mock.patch.object(
                    release_version,
                    "list_changed_files",
                    return_value=["client/src/modsync_client/tray.py"],
                ),
                mock.patch.object(release_version, "tag_exists", return_value=False),
            ):
                errors = release_version.check_client_version(
                    self._pr_ctx(),
                    pyproject_path=pyproject,
                    init_path=init_file,
                    lock_path=lock_file,
                )
        self.assertEqual(errors, [])

    def test_fails_when_version_files_are_out_of_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pyproject, init_file, lock_file = self._write_version_files(
                Path(tmp),
                pyproject_ver="0.1.6",
                init_ver="0.1.5",
                lock_ver="0.1.6",
            )
            with mock.patch.object(release_version, "list_changed_files", return_value=[]):
                errors = release_version.check_client_version(
                    self._pr_ctx(),
                    pyproject_path=pyproject,
                    init_path=init_file,
                    lock_path=lock_file,
                )
        self.assertEqual(len(errors), 1)
        self.assertIn("version mismatch", errors[0])

    def test_fails_when_shipped_client_files_changed_on_already_released_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pyproject, init_file, lock_file = self._write_version_files(
                Path(tmp),
                pyproject_ver="0.1.5",
                init_ver="0.1.5",
                lock_ver="0.1.5",
            )
            with (
                mock.patch.object(
                    release_version,
                    "list_changed_files",
                    return_value=["client/src/modsync_client/tray.py"],
                ),
                mock.patch.object(release_version, "tag_exists", return_value=True),
            ):
                errors = release_version.check_client_version(
                    self._pr_ctx(),
                    pyproject_path=pyproject,
                    init_path=init_file,
                    lock_path=lock_file,
                )
        self.assertEqual(len(errors), 1)
        self.assertIn("client-v0.1.5", errors[0])

    def test_ignores_non_shipped_client_changes_when_tag_already_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pyproject, init_file, lock_file = self._write_version_files(
                Path(tmp),
                pyproject_ver="0.1.5",
                init_ver="0.1.5",
                lock_ver="0.1.5",
            )
            with (
                mock.patch.object(
                    release_version,
                    "list_changed_files",
                    return_value=[
                        "client/tests/test_tray.py",
                        "client/README.md",
                        "client/AGENTS.md",
                        "client-e2e/test_tray.py",
                    ],
                ),
                mock.patch.object(release_version, "tag_exists", return_value=True),
            ):
                errors = release_version.check_client_version(
                    self._pr_ctx(),
                    pyproject_path=pyproject,
                    init_path=init_file,
                    lock_path=lock_file,
                )
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
