"""Unit tests for ci/publish_images.py."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from ci.github_env import GitHubContext  # noqa: E402
from ci.publish_images import images_for_changed_paths, resolve_publish_matrix_outputs  # noqa: E402

ALL_IMAGES = ["mc-server", "modsync-api", "mc-ai-sidecar"]


def _ctx(event_name: str, *, base_ref: str = "", before: str = "") -> GitHubContext:
    return GitHubContext(
        event_name=event_name,
        repository="org/repo",
        sha="abc",
        ref="refs/heads/main",
        ref_name="main",
        base_ref=base_ref,
        output_path=None,
        event_payload={"before": before} if before else {},
    )


def _names(paths: list[str] | None) -> list[str]:
    return [item["image"] for item in images_for_changed_paths(paths)]


class ImagesForChangedPathsTests(unittest.TestCase):
    def test_server_change_selects_only_mc_server(self) -> None:
        self.assertEqual(_names(["server/sync_mods/reconcile.py", "README.md"]), ["mc-server"])

    def test_modsync_api_change_selects_only_modsync_api(self) -> None:
        self.assertEqual(_names(["modsync_api/app/admin.py"]), ["modsync-api"])

    def test_mc_ai_sidecar_change_selects_only_mc_ai_sidecar(self) -> None:
        self.assertEqual(_names(["mc-ai-sidecar/src/mc_ai_sidecar/main.py"]), ["mc-ai-sidecar"])

    def test_changes_in_all_contexts_select_all(self) -> None:
        self.assertEqual(
            _names(["./server/Dockerfile", "modsync_api/pyproject.toml", "mc-ai-sidecar/Dockerfile"]),
            ALL_IMAGES,
        )

    def test_lockfile_change_selects_only_modsync_api(self) -> None:
        self.assertEqual(_names(["modpack.lock.json"]), ["modsync-api"])

    def test_unrelated_changes_select_nothing(self) -> None:
        self.assertEqual(_names(["client/src/x.py", "docs/a.md", "client/modpack.lock.json"]), [])

    def test_test_only_changes_select_nothing(self) -> None:
        paths = [
            "server/sync_mods/tests/test_reconcile.py",
            "server/mods/chunky/test_sync.py",
            "modsync_api/tests/test_admin.py",
            "mc-ai-sidecar/tests/test_index.py",
            "server/sync_mods/__pycache__/x.pyc",
        ]
        self.assertEqual(_names(paths), [])

    def test_workflow_change_selects_all(self) -> None:
        self.assertEqual(_names([".github/workflows/publish-images.yml"]), ALL_IMAGES)

    def test_unknown_diff_selects_all(self) -> None:
        self.assertEqual(_names(None), ALL_IMAGES)

    def test_directory_name_prefix_does_not_match(self) -> None:
        self.assertEqual(_names(["server_backup/notes.txt", "modsync_api_old/x.py"]), [])


class ResolvePublishMatrixOutputsTests(unittest.TestCase):
    def test_push_uses_before_sha_diff(self) -> None:
        calls: list[dict[str, str]] = []

        def lister(**kwargs: str) -> list[str]:
            calls.append(kwargs)
            return ["modsync_api/app/main.py"]

        outputs = resolve_publish_matrix_outputs(_ctx("push", before="deadbeef"), list_changed=lister)

        self.assertEqual([item["image"] for item in json.loads(outputs["include"])], ["modsync-api"])
        self.assertEqual(calls, [{"event": "push", "before_sha": "deadbeef", "base_ref": ""}])

    def test_pull_request_uses_base_ref_diff(self) -> None:
        calls: list[dict[str, str]] = []

        def lister(**kwargs: str) -> list[str]:
            calls.append(kwargs)
            return ["server/Dockerfile"]

        outputs = resolve_publish_matrix_outputs(_ctx("pull_request", base_ref="develop"), list_changed=lister)

        self.assertEqual([item["image"] for item in json.loads(outputs["include"])], ["mc-server"])
        self.assertEqual(calls[0]["base_ref"], "develop")

    def test_manual_dispatch_builds_all_without_diffing(self) -> None:
        def lister(**kwargs: str) -> list[str]:
            raise AssertionError("workflow_dispatch must not diff")

        outputs = resolve_publish_matrix_outputs(_ctx("workflow_dispatch"), list_changed=lister)

        self.assertEqual(
            json.loads(outputs["include"]),
            [
                {"image": "mc-server", "context": "server", "dockerfile": "server/Dockerfile", "stage": ""},
                {
                    "image": "modsync-api",
                    "context": "modsync_api",
                    "dockerfile": "modsync_api/Dockerfile",
                    "stage": "modpack.lock.json",
                },
                {
                    "image": "mc-ai-sidecar",
                    "context": "mc-ai-sidecar",
                    "dockerfile": "mc-ai-sidecar/Dockerfile",
                    "stage": "",
                },
            ],
        )


if __name__ == "__main__":
    unittest.main()
