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
from ci.publish_images import resolve_publish_matrix_outputs, select_publish_images  # noqa: E402


def _ctx(event_name: str) -> GitHubContext:
    return GitHubContext(
        event_name=event_name,
        repository="org/repo",
        sha="abc",
        ref="refs/heads/main",
        ref_name="main",
        base_ref="",
        output_path=None,
        event_payload={},
    )


class PublishImagesTests(unittest.TestCase):
    def test_push_and_pr_select_both_images_regardless_of_flags(self) -> None:
        for event in ("push", "pull_request"):
            selected = select_publish_images(
                event_name=event,
                build_mc=False,
                build_modsync_api=False,
            )
            self.assertEqual([item["image"] for item in selected], ["mc-server", "modsync-api"])

    def test_workflow_call_filters_by_inputs(self) -> None:
        mc_only = select_publish_images(event_name="workflow_call", build_mc=True, build_modsync_api=False)
        self.assertEqual([item["image"] for item in mc_only], ["mc-server"])

        api_only = select_publish_images(event_name="workflow_call", build_mc=False, build_modsync_api=True)
        self.assertEqual([item["image"] for item in api_only], ["modsync-api"])

        neither = select_publish_images(event_name="workflow_call", build_mc=False, build_modsync_api=False)
        self.assertEqual(neither, [])

    def test_resolve_publish_matrix_outputs_parses_env_booleans(self) -> None:
        outputs = resolve_publish_matrix_outputs(
            _ctx("workflow_call"),
            env={"BUILD_MC": "false", "BUILD_MODSYNC_API": "true"},
        )
        decoded = json.loads(outputs["include"])
        self.assertEqual(
            decoded,
            [{"image": "modsync-api", "context": "modsync_api", "dockerfile": "modsync_api/Dockerfile"}],
        )


if __name__ == "__main__":
    unittest.main()
