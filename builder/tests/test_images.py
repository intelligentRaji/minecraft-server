"""Unit tests for builder/images.py and the `build` command."""

from __future__ import annotations

import contextlib
import io
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from builder import __main__ as builder_main  # noqa: E402
from builder import images  # noqa: E402

ROOT = Path("/repo")


class SelectImageSpecsTests(unittest.TestCase):
    def test_empty_selection_returns_all_images_in_order(self) -> None:
        names = [spec["image"] for spec in images.select_image_specs([])]
        self.assertEqual(names, ["mc-server", "modsync-api"])

    def test_selection_keeps_canonical_order(self) -> None:
        names = [spec["image"] for spec in images.select_image_specs(["modsync-api", "mc-server"])]
        self.assertEqual(names, ["mc-server", "modsync-api"])

    def test_unknown_image_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown image\\(s\\): nope"):
            images.select_image_specs(["nope"])


class BuildCommandsTests(unittest.TestCase):
    def test_uses_ci_dockerfile_and_context_with_tagged_ref(self) -> None:
        cmds = images.build_commands(ROOT, ["mc-server"], registry="ghcr.io/owner/", tag="local")
        self.assertEqual(
            cmds,
            [
                [
                    "docker",
                    "build",
                    "--tag",
                    "ghcr.io/owner/mc-server:local",
                    "--file",
                    "/repo/server/Dockerfile",
                    "/repo/server",
                ]
            ],
        )


class BuildImagesTests(unittest.TestCase):
    def test_stops_at_first_failing_build(self) -> None:
        ran: list[list[str]] = []

        def runner(cmd: list[str]) -> int:
            ran.append(cmd)
            return 3

        with contextlib.redirect_stdout(io.StringIO()):
            code = images.build_images(ROOT, [], runner=runner)
        self.assertEqual(code, 3)
        self.assertEqual(len(ran), 1)

    def test_dry_run_prints_without_running(self) -> None:
        def runner(cmd: list[str]) -> int:
            raise AssertionError("runner must not be called in dry-run")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = images.build_images(ROOT, ["modsync-api"], tag="dev", dry_run=True, runner=runner)
        self.assertEqual(code, 0)
        self.assertIn("[DRY-RUN] docker build --tag ghcr.io/intelligentraji/modsync-api:dev", out.getvalue())


class BuildCliTests(unittest.TestCase):
    def test_unknown_image_exits_with_usage_error(self) -> None:
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(builder_main.main(["build", "bogus", "--dry-run"]), 2)
        self.assertIn("Unknown image(s): bogus", err.getvalue())


if __name__ == "__main__":
    unittest.main()
