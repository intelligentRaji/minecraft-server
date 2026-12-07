"""E2E tests for ModSync system-tray boot, v99.0.0 self-update relaunch, and live WS push."""

from __future__ import annotations

import contextlib
import json
import shutil
import subprocess
import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest

from helpers.api_server import ModSyncTestServer
from helpers.client_cli import (
    EXIT_CODE_SUCCESS,
    TIMEOUT_SYNC,
    TRACEBACK_MARKER,
    ModSyncCli,
)
from helpers.dialog_driver import BaseDialogDriver, DialogWindow, is_ci_environment
from helpers.env import IsolatedClientEnv
from helpers.fake_github import DEFAULT_FAKE_RELEASE_VERSION, FakeGitHubReleasesServer
from helpers.fixtures import (
    CFG_KEY_CLIENT_TOKEN,
    CFG_KEY_MODS_DIR,
    CFG_KEY_SERVER_URL,
    BinaryPayloads,
    DefaultMods,
    PersistedConfigSnapshot,
    compute_sha256,
)
from helpers.onboarding_wizard import (
    DIALOG_TITLE_SELECT_FOLDER,
    DIALOG_TITLE_SETUP,
)
from helpers.polling import FatalPollError, terminate_process_tree, wait_until

TRAY_MENU_CONFIGURE = "Configure..."
TRAY_MENU_CHECK_UPDATES = "Check for Updates..."
TRAY_MENU_QUIT = "Quit"
DIALOG_TITLE_UPDATE_CHECK = "ModSync Update Check"
UP_TO_DATE_RELEASE_VERSION = "0.0.1"

TRAY_CRASH_MARKERS = (
    "ImportError",
    "ModuleNotFoundError",
    "[PYI-",
    TRACEBACK_MARKER,
    "Failed to dock icon",
    "AssertionError",
)


def _require_system_tray(dialog_driver: BaseDialogDriver) -> None:
    if sys.platform != "win32" and not dialog_driver.has_system_tray:
        msg = "X11 system tray (tint2) is unavailable in this environment"
        if is_ci_environment():
            pytest.fail(msg)
        pytest.skip(msg)


def _assert_clean_tray_logs(stderr_text: str, *, context: str) -> None:
    for marker in TRAY_CRASH_MARKERS:
        assert marker not in stderr_text, (
            f"Unexpected tray error marker {marker!r} in {context} stderr:\n{stderr_text}"
        )


def _require_tray_menu(dialog_driver: BaseDialogDriver) -> None:
    _require_system_tray(dialog_driver)
    if not dialog_driver.supports_tray_menu:
        pytest.skip("Tray context menu automation is only supported on platforms with native tray menus")


def _read_stderr(stderr_log: Path) -> str:
    if not stderr_log.is_file():
        return ""
    return stderr_log.read_text(encoding="utf-8", errors="replace")


@contextlib.contextmanager
def _running_ready_tray(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
    *,
    release_version: str = DEFAULT_FAKE_RELEASE_VERSION,
) -> Generator[tuple[subprocess.Popen[str], Path, FakeGitHubReleasesServer]]:
    """Start ModSync in tray mode, wait for initial sync + WS + tray readiness, and guarantee teardown."""
    mods_dir = isolated_env.mods_dir
    with FakeGitHubReleasesServer(
        version=release_version,
        asset_name=client_cli.release_asset_name,
        asset_payload=BinaryPayloads.VALID_RELEASE,
    ) as fake_github:
        proc = client_cli.start_tray(
            server_url=api_server.server_url,
            token=api_server.client_token,
            github_api_url=fake_github.base_url,
            env_overrides=dialog_driver.prepare_env(isolated_env.env),
        )
        _, stderr_log = client_cli.get_log_paths(proc)
        try:
            initial_state: dict[str, Any] = {}

            def _initial_ready() -> bool:
                stderr_text = _read_stderr(stderr_log)
                for marker in TRAY_CRASH_MARKERS:
                    if marker in stderr_text:
                        raise FatalPollError(f"ModSync tray crashed during startup:\n{stderr_text}")
                if proc.poll() is not None:
                    raise FatalPollError(
                        f"ModSync tray process exited early with code {proc.returncode}: {stderr_text!r}"
                    )
                has_create = (mods_dir / DefaultMods.CREATE_V1.filename).is_file()
                has_jei = (mods_dir / DefaultMods.JEI_V1.filename).is_file()
                clients = api_server.connected_clients()
                update_checked = fake_github.releases_path in fake_github.requests_seen
                initial_state.update(
                    {
                        "has_create": has_create,
                        "has_jei": has_jei,
                        "connected_clients": clients,
                        "update_checked": update_checked,
                        "requests_seen": fake_github.requests_seen,
                    }
                )
                return has_create and has_jei and clients >= 1 and update_checked

            try:
                wait_until(
                    _initial_ready,
                    timeout=TIMEOUT_SYNC,
                    description="tray mode initial sync, WS connection, and startup update check",
                )
            except TimeoutError as exc:
                raise TimeoutError(
                    f"{exc}; last observed state={initial_state}; stderr={_read_stderr(stderr_log)!r}"
                ) from exc

            if dialog_driver.supports_tray_menu:
                dialog_driver.wait_for_tray_ready(proc.pid)

            yield proc, stderr_log, fake_github
        except BaseException as exc:
            shot_path = stderr_log.parent / "tray_failure.png"
            try:
                captured = dialog_driver.capture_screenshot(shot_path)
                shot_detail = str(captured) if captured is not None else "<unavailable>"
            except Exception as shot_exc:
                shot_detail = f"<screenshot-error: {shot_exc}>"
            try:
                visible: list[object] = [
                    (w.handle, w.title, w.class_name)
                    for w in dialog_driver.list_visible_windows(proc.pid)
                ]
            except Exception as win_exc:
                visible = [f"<window-list-error: {win_exc}>"]
            stderr_tail = _read_stderr(stderr_log).strip()[-4000:]
            exc.add_note(
                f"Live tray diagnostics before teardown: proc_rc={proc.poll()!r}, "
                f"screenshot={shot_detail}, visible_windows={visible!r}, stderr={stderr_tail!r}"
            )
            raise
        finally:
            terminate_process_tree(proc)


def _open_configure_to_folder_picker(
    proc: subprocess.Popen[str],
    dialog_driver: BaseDialogDriver,
    invite_url: str,
    *,
    check_each_step: bool = False,
) -> DialogWindow:
    """Open tray 'Configure...', complete Steps 1 and 2, and return the Step 3 folder picker."""
    dialog_driver.click_tray_menu_item(proc.pid, TRAY_MENU_CONFIGURE)

    invite_dialog = dialog_driver.wait_for_dialog(proc.pid, DIALOG_TITLE_SETUP)
    if check_each_step:
        dialog_driver.assert_tray_responsive(proc.pid)
    dialog_driver.enter_text_and_accept(invite_dialog, invite_url)

    notice_dialog = dialog_driver.wait_for_dialog(
        proc.pid,
        DIALOG_TITLE_SETUP,
        exclude_handles={invite_dialog.handle},
    )
    if check_each_step:
        dialog_driver.assert_tray_responsive(proc.pid)
    dialog_driver.accept_dialog(notice_dialog)

    folder_dialog = dialog_driver.wait_for_dialog(proc.pid, DIALOG_TITLE_SELECT_FOLDER)
    dialog_driver.assert_tray_responsive(proc.pid)
    return folder_dialog


def _quit_tray_and_assert_clean(
    proc: subprocess.Popen[str],
    stderr_log: Path,
    dialog_driver: BaseDialogDriver,
    *,
    context: str,
) -> None:
    dialog_driver.click_tray_menu_item(proc.pid, TRAY_MENU_QUIT)
    rc = proc.wait(timeout=TIMEOUT_SYNC)
    stderr_text = _read_stderr(stderr_log)
    assert rc == EXIT_CODE_SUCCESS, (
        f"Expected clean tray exit code {EXIT_CODE_SUCCESS} after clicking {TRAY_MENU_QUIT!r} "
        f"({context}), got {rc}: {stderr_text!r}"
    )
    _assert_clean_tray_logs(stderr_text, context=context)


def test_self_update_relaunch_boots_tray_cleanly_without_pyinstaller_env_leak(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    updated_modsync_bin: Path,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
    tmp_path: Path,
) -> None:
    """Self-updating to v99.0.0 and relaunching must boot tray mode cleanly without env leaks."""
    _require_system_tray(dialog_driver)

    target_bin = tmp_path / "relaunch-e2e" / client_cli.platform_asset_name
    target_bin.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(client_cli.binary, target_bin)

    isolated_env.config_path.parent.mkdir(parents=True, exist_ok=True)
    isolated_env.config_path.write_text(
        json.dumps(
            {
                CFG_KEY_SERVER_URL: api_server.server_url,
                CFG_KEY_MODS_DIR: str(isolated_env.mods_dir),
                CFG_KEY_CLIENT_TOKEN: api_server.client_token,
            }
        ),
        encoding="utf-8",
    )

    expected_user_agent = f"ModSync/{DEFAULT_FAKE_RELEASE_VERSION}"
    with (
        FakeGitHubReleasesServer(
            version=DEFAULT_FAKE_RELEASE_VERSION,
            asset_name=client_cli.platform_asset_name,
            asset_payload=updated_modsync_bin.read_bytes(),
        ) as fake_github,
        client_cli.spawn_tracked_relaunch(
            github_api_url=fake_github.base_url,
            binary=target_bin,
            env_overrides=dialog_driver.prepare_env(isolated_env.env),
        ) as relaunch,
    ):
        rc = relaunch.wait_parent()
        assert rc == EXIT_CODE_SUCCESS, (
            f"--update --relaunch failed (rc={rc}): {relaunch.read_stderr()!r}"
        )

        def _relaunched_ready() -> bool:
            stderr_text = relaunch.read_stderr()
            for marker in TRAY_CRASH_MARKERS:
                if marker in stderr_text:
                    raise FatalPollError(f"Relaunched ModSync tray crashed:\n{stderr_text}")
            return (
                relaunch.is_child_running()
                and api_server.connected_clients() >= 1
                and expected_user_agent in fake_github.user_agents_seen
            )

        try:
            wait_until(
                _relaunched_ready,
                timeout=TIMEOUT_SYNC,
                description="relaunched v99.0.0 tray process to boot, check updates, and connect WS",
            )
        except TimeoutError as exc:
            raise TimeoutError(
                f"{exc}; user_agents={fake_github.user_agents_seen!r}, "
                f"stderr={relaunch.read_stderr()!r}"
            ) from exc

        _assert_clean_tray_logs(relaunch.read_stderr(), context="relaunched tray")


def test_tray_mode_boots_checks_updates_and_applies_live_ws_update(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
) -> None:
    """Tray mode docks on tint2/Windows, checks GitHub Releases without downloading, and applies WS reload updates."""
    _require_system_tray(dialog_driver)
    mods_dir = isolated_env.mods_dir

    with _running_ready_tray(client_cli, dialog_driver, api_server, isolated_env) as (
        proc,
        stderr_log,
        fake_github,
    ):
        assert fake_github.asset_path not in fake_github.requests_seen, (
            f"Startup update check must only notify, not download {fake_github.asset_path}; "
            f"requests_seen={fake_github.requests_seen}"
        )

        _, waystones_sha = api_server.write_mod(DefaultMods.WAYSTONES_V1)
        changed, notified_clients = api_server.reload()
        assert changed is True, "Expected /api/reload to detect new WAYSTONES_V1 mod"
        assert notified_clients >= 1, (
            f"Expected at least 1 connected WebSocket client to be notified, got {notified_clients}"
        )

        ws_state: dict[str, Any] = {}

        def _ws_updated() -> bool:
            if proc.poll() is not None:
                raise FatalPollError(
                    f"ModSync tray process exited during WS update with code {proc.returncode}"
                )
            waystones_path = mods_dir / DefaultMods.WAYSTONES_V1.filename
            exists = waystones_path.is_file()
            actual_sha = compute_sha256(waystones_path) if exists else None
            ws_state.update(
                {
                    "waystones_exists": exists,
                    "actual_sha": actual_sha,
                    "expected_sha": waystones_sha,
                    "mods_dir_contents": sorted(p.name for p in mods_dir.iterdir()),
                }
            )
            return exists and actual_sha == waystones_sha

        try:
            wait_until(
                _ws_updated,
                timeout=TIMEOUT_SYNC,
                description="tray mode live WebSocket modpack update",
            )
        except TimeoutError as exc:
            raise TimeoutError(f"{exc}; last observed state={ws_state}") from exc

        assert proc.poll() is None, (
            f"Tray process should still be running after live update, exited with code {proc.returncode}"
        )
        _assert_clean_tray_logs(_read_stderr(stderr_log), context="tray mode")


def test_tray_configure_reconfigures_folder_and_syncs_without_freezing(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
) -> None:
    """Tray 'Configure...' keeps tray responsive across all 3 modals, updates config, and syncs new folder."""
    _require_tray_menu(dialog_driver)
    reconfigured_mc_dir = isolated_env.root / "ReconfiguredMinecraftProfile"
    reconfigured_mc_dir.mkdir(parents=True, exist_ok=True)
    expected_mods_dir = reconfigured_mc_dir / "mods"

    with _running_ready_tray(client_cli, dialog_driver, api_server, isolated_env) as (
        proc,
        stderr_log,
        _fake_github,
    ):
        folder_dialog = _open_configure_to_folder_picker(
            proc,
            dialog_driver,
            api_server.build_invite_url(),
            check_each_step=True,
        )
        dialog_driver.select_folder(folder_dialog, reconfigured_mc_dir)

        reconfig_state: dict[str, Any] = {}

        def _reconfigured_and_synced() -> bool:
            if proc.poll() is not None:
                raise FatalPollError(
                    f"ModSync tray exited unexpectedly after Configure... (rc={proc.returncode}): "
                    f"{_read_stderr(stderr_log)!r}"
                )
            cfg_snapshot = (
                PersistedConfigSnapshot.from_file(isolated_env.config_path)
                if isolated_env.config_path.is_file()
                else None
            )
            has_create = (expected_mods_dir / DefaultMods.CREATE_V1.filename).is_file()
            has_jei = (expected_mods_dir / DefaultMods.JEI_V1.filename).is_file()
            reconfig_state.update(
                {
                    "saved_mods_dir": str(cfg_snapshot.mods_dir) if cfg_snapshot else None,
                    "expected_mods_dir": str(expected_mods_dir),
                    "has_create": has_create,
                    "has_jei": has_jei,
                }
            )
            return (
                cfg_snapshot is not None
                and cfg_snapshot.mods_dir == expected_mods_dir
                and has_create
                and has_jei
            )

        try:
            wait_until(
                _reconfigured_and_synced,
                timeout=TIMEOUT_SYNC,
                description="tray Configure... to persist new mods_dir and sync mods into it",
            )
        except TimeoutError as exc:
            raise TimeoutError(
                f"{exc}; last observed state={reconfig_state}; stderr={_read_stderr(stderr_log)!r}"
            ) from exc

        _quit_tray_and_assert_clean(
            proc,
            stderr_log,
            dialog_driver,
            context="tray configure completion",
        )


def test_tray_configure_cancel_folder_picker_keeps_config_and_tray_responsive(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
) -> None:
    """Cancelling the Step 3 folder picker from tray 'Configure...' preserves config and tray responsiveness."""
    _require_tray_menu(dialog_driver)

    with _running_ready_tray(client_cli, dialog_driver, api_server, isolated_env) as (
        proc,
        stderr_log,
        _fake_github,
    ):
        original_config = isolated_env.config_path.read_text(encoding="utf-8")

        folder_dialog = _open_configure_to_folder_picker(
            proc,
            dialog_driver,
            api_server.build_invite_url(),
        )
        dialog_driver.cancel_or_close_dialog(folder_dialog)
        dialog_driver.wait_for_dialog_closed(folder_dialog)

        assert proc.poll() is None, (
            f"Tray process should stay running after cancelling Configure... (rc={proc.returncode})"
        )
        assert isolated_env.config_path.read_text(encoding="utf-8") == original_config, (
            "Cancelling Configure... folder picker must leave config.json unchanged"
        )
        dialog_driver.assert_tray_responsive(proc.pid)

        _quit_tray_and_assert_clean(
            proc,
            stderr_log,
            dialog_driver,
            context="tray configure cancel",
        )


def test_tray_check_for_updates_dialog_responds_without_freezing_tray(
    client_cli: ModSyncCli,
    dialog_driver: BaseDialogDriver,
    api_server: ModSyncTestServer,
    isolated_env: IsolatedClientEnv,
) -> None:
    """Tray 'Check for Updates...' marshals its modal onto the main UI thread without freezing the tray."""
    _require_tray_menu(dialog_driver)

    with _running_ready_tray(
        client_cli,
        dialog_driver,
        api_server,
        isolated_env,
        release_version=UP_TO_DATE_RELEASE_VERSION,
    ) as (proc, stderr_log, _fake_github):
        dialog_driver.click_tray_menu_item(proc.pid, TRAY_MENU_CHECK_UPDATES)

        update_dialog = dialog_driver.wait_for_dialog(proc.pid, DIALOG_TITLE_UPDATE_CHECK)
        dialog_driver.assert_tray_responsive(proc.pid)
        dialog_driver.accept_dialog(update_dialog)
        dialog_driver.wait_for_dialog_closed(update_dialog)

        assert proc.poll() is None, (
            f"Tray process should remain alive after dismissing update dialog (rc={proc.returncode})"
        )
        dialog_driver.assert_tray_responsive(proc.pid)

        _quit_tray_and_assert_clean(
            proc,
            stderr_log,
            dialog_driver,
            context="tray check for updates",
        )
