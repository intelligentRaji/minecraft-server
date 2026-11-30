"""Unit tests for ci.prod_deploy."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from ci import __main__ as ci_main
from ci import prod_deploy
from ci.github_env import GitHubContext


def _ctx(
    *,
    event_name: str = "push",
    ref: str = "refs/heads/main",
    before: str = "",
    inputs: dict[str, object] | None = None,
    output_path: Path | None = None,
) -> GitHubContext:
    payload: dict[str, object] = {}
    if before:
        payload["before"] = before
    if inputs is not None:
        payload["inputs"] = inputs
    return GitHubContext(
        event_name=event_name,
        repository="owner/minecraft-server",
        sha="deadbeef",
        ref=ref,
        ref_name="main",
        base_ref="",
        output_path=output_path,
        event_payload=payload,
    )


class ProdDeployPlanTests(unittest.TestCase):
    def test_classify_none_defaults_to_full_recreate(self) -> None:
        plan = prod_deploy.classify_prod_paths(None)
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.restart_mc)
        self.assertTrue(plan.rebuild_modsync_api)
        self.assertFalse(plan.dry_run)

    def test_non_runtime_paths_skip_deploy(self) -> None:
        plan = prod_deploy.classify_prod_paths(
            [
                "README.md",
                "client/src/modsync_client/main.py",
                "docker-compose.local.yml",
                "server/mods/create/AGENTS.md",
                "server/mods/create/test_sync.py",
                "server/sync_mods/tests/test_cli.py",
                "server/sync_mod_configurations/tests/test_cli.py",
                "modsync_api/tests/test_main.py",
                ".github/workflows/ci.yml",
            ]
        )
        self.assertFalse(plan.should_deploy)
        self.assertFalse(plan.restart_mc)
        self.assertFalse(plan.rebuild_modsync_api)
        self.assertFalse(plan.sync_modpack)
        self.assertFalse(plan.reload_modsync_api)
        self.assertEqual(plan.changed_runtime_paths, ())

    def test_client_only_lockfile_change_syncs_modpack_and_reloads_without_restarting_mc(self) -> None:
        plan = prod_deploy.classify_prod_paths(
            ["modpack.lock.json"],
            changed_lock_categories={"client-only"},
        )
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.sync_modpack)
        self.assertTrue(plan.reload_modsync_api)
        self.assertFalse(plan.restart_mc)
        self.assertFalse(plan.rebuild_modsync_api)

    def test_server_lockfile_change_syncs_modpack_and_restarts_mc(self) -> None:
        plan = prod_deploy.classify_prod_paths(
            ["modpack.lock.json"],
            changed_lock_categories={"server-only", "client-only"},
        )
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.sync_modpack)
        self.assertTrue(plan.restart_mc)
        self.assertFalse(plan.reload_modsync_api)
        self.assertFalse(plan.rebuild_modsync_api)

    def test_modsync_api_only_rebuilds_api_without_restarting_mc(self) -> None:
        plan = prod_deploy.classify_prod_paths(["modsync_api/app/main.py", "README.md"])
        self.assertTrue(plan.should_deploy)
        self.assertFalse(plan.restart_mc)
        self.assertTrue(plan.rebuild_modsync_api)
        self.assertEqual(plan.changed_runtime_paths, ("modsync_api/app/main.py",))

    def test_server_config_only_restarts_mc_without_rebuilding_api(self) -> None:
        plan = prod_deploy.classify_prod_paths(
            [
                "./server/Dockerfile",
                "server/docker-entrypoint.sh",
                "server/sync_mods/cli.py",
                "server/mods/create/configs/common.toml",
                "server/mods/_bridge/helpers.py",
            ]
        )
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.restart_mc)
        self.assertFalse(plan.rebuild_modsync_api)
        self.assertEqual(
            plan.changed_runtime_paths,
            (
                "server/Dockerfile",
                "server/docker-entrypoint.sh",
                "server/sync_mods/cli.py",
                "server/mods/create/configs/common.toml",
                "server/mods/_bridge/helpers.py",
            ),
        )

    def test_prod_compose_restarts_mc_and_rebuilds_api(self) -> None:
        plan = prod_deploy.classify_prod_paths(["docker-compose.yml"])
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.restart_mc)
        self.assertTrue(plan.rebuild_modsync_api)

    def test_mixed_api_and_server_mods_enable_both_flags(self) -> None:
        plan = prod_deploy.classify_prod_paths(
            ["  ./modsync_api/app/main.py ", "modsync_api/app/main.py", "server/mods/create/sync.py"]
        )
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.restart_mc)
        self.assertTrue(plan.rebuild_modsync_api)
        self.assertEqual(
            plan.changed_runtime_paths,
            ("modsync_api/app/main.py", "server/mods/create/sync.py"),
        )

    def test_workflow_dispatch_defaults_all_boolean_flags_false(self) -> None:
        plan = prod_deploy.resolve_prod_deploy_plan(_ctx(event_name="workflow_dispatch", inputs={}))
        self.assertTrue(plan.should_deploy)
        self.assertFalse(plan.dry_run)
        self.assertFalse(plan.restart_mc)
        self.assertFalse(plan.rebuild_modsync_api)

    def test_workflow_dispatch_respects_manual_inputs(self) -> None:
        plan = prod_deploy.resolve_prod_deploy_plan(
            _ctx(
                event_name="workflow_dispatch",
                inputs={
                    "dry_run": "true",
                    "force_restart_mc": True,
                    "force_rebuild_modsync_api": "false",
                    "force_sync_modpack": "true",
                },
            )
        )
        self.assertTrue(plan.should_deploy)
        self.assertTrue(plan.dry_run)
        self.assertTrue(plan.restart_mc)
        self.assertFalse(plan.rebuild_modsync_api)
        self.assertTrue(plan.sync_modpack)
        self.assertFalse(plan.reload_modsync_api)

    def test_push_to_non_main_branch_does_not_deploy(self) -> None:
        dev_push = prod_deploy.resolve_prod_deploy_plan(_ctx(event_name="push", ref="refs/heads/develop"))
        self.assertFalse(dev_push.should_deploy)

    def test_unsupported_event_does_not_deploy(self) -> None:
        pr_event = prod_deploy.resolve_prod_deploy_plan(_ctx(event_name="pull_request", ref="refs/heads/main"))
        self.assertFalse(pr_event.should_deploy)

    def test_push_in_git_repo_and_cli_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            repo.mkdir()
            env = {
                **os.environ,
                "GIT_AUTHOR_NAME": "Test",
                "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test",
                "GIT_COMMITTER_EMAIL": "test@example.com",
            }

            def git(*args: str) -> str:
                return subprocess.run(
                    ["git", *args],
                    cwd=repo,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()

            git("init", "-b", "main")
            (repo / "README.md").write_text("v1\n", encoding="utf-8")
            (repo / "modsync_api" / "app").mkdir(parents=True)
            (repo / "modsync_api" / "app" / "main.py").write_text("v1\n", encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "init")
            before_sha = git("rev-parse", "HEAD")

            (repo / "modsync_api" / "app" / "main.py").write_text("v2\n", encoding="utf-8")
            git("add", "modsync_api/app/main.py")
            git("commit", "-m", "update api")

            event_file = root / "event.json"
            event_file.write_text(json.dumps({"before": before_sha}), encoding="utf-8")
            output_file = root / "github_output.txt"

            prev_cwd = os.getcwd()
            prev_env = os.environ.copy()
            os.chdir(repo)
            try:
                for key in list(os.environ):
                    if key.startswith("GITHUB_"):
                        os.environ.pop(key)
                os.environ["GITHUB_EVENT_NAME"] = "push"
                os.environ["GITHUB_REF"] = "refs/heads/main"
                os.environ["GITHUB_EVENT_PATH"] = str(event_file)
                os.environ["GITHUB_OUTPUT"] = str(output_file)
                rc = ci_main.main(["plan-prod-deploy"])
            finally:
                os.chdir(prev_cwd)
                os.environ.clear()
                os.environ.update(prev_env)

            self.assertEqual(rc, 0)
            written = dict(
                line.split("=", 1) for line in output_file.read_text(encoding="utf-8").splitlines() if "=" in line
            )
            self.assertEqual(written["should_deploy"], "true")
            self.assertEqual(written["restart_mc"], "false")
            self.assertEqual(written["rebuild_modsync_api"], "true")
            self.assertEqual(written["sync_modpack"], "false")
            self.assertEqual(written["reload_modsync_api"], "false")
            self.assertEqual(written["dry_run"], "false")
            self.assertEqual(written["changed_count"], "1")
            self.assertIn("1 production runtime", written["reason"])

            # Verify client-only modpack.lock.json change skips mc restart & triggers reload
            lock_v1 = {
                "schema_version": 1,
                "mods": [
                    {
                        "category": "client-only",
                        "filename": "iris.jar",
                        "sha256": "a" * 64,
                        "size": 10,
                        "source": "modrinth",
                        "url": "https://cdn.modrinth.com/data/x/v1/iris.jar",
                    }
                ],
            }
            lock_v2 = {
                "schema_version": 1,
                "mods": [
                    {
                        "category": "client-only",
                        "filename": "iris.jar",
                        "sha256": "b" * 64,
                        "size": 12,
                        "source": "modrinth",
                        "url": "https://cdn.modrinth.com/data/x/v2/iris.jar",
                    }
                ],
            }
            (repo / "modpack.lock.json").write_text(json.dumps(lock_v1), encoding="utf-8")
            git("add", "modpack.lock.json")
            git("commit", "-m", "add lock")
            before_lock_sha = git("rev-parse", "HEAD")

            (repo / "modpack.lock.json").write_text(json.dumps(lock_v2), encoding="utf-8")
            git("add", "modpack.lock.json")
            git("commit", "-m", "update iris")

            os.chdir(repo)
            try:
                lock_cats = prod_deploy.diff_git_lock_categories(before_lock_sha, "HEAD")
            finally:
                os.chdir(prev_cwd)
            self.assertEqual(lock_cats, {"client-only"})


if __name__ == "__main__":
    unittest.main()
