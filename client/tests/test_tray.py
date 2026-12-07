"""Unit tests for ModSyncTrayApp without requiring a live X11/Windows display."""

from __future__ import annotations

import importlib
import queue
import sys
import threading
import time
import types
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from modsync_client import __version__
from modsync_client.config import Config
from modsync_client.syncer import SyncResult, SyncStatus
from modsync_client.updater import UpdateInfo
from modsync_client.ws_client import StatusCallback


class FakeMenuItem:
    """Minimal pystray.MenuItem double supporting callable text, checked, and enabled."""

    def __init__(
        self,
        text: str | Callable[[FakeMenuItem], str],
        action: Callable[[object, FakeMenuItem], object] | None,
        checked: bool | Callable[[FakeMenuItem], bool] | None = None,
        enabled: bool | Callable[[FakeMenuItem], bool] = True,
    ) -> None:
        self._text = text
        self.action = action
        self._checked = checked
        self._enabled = enabled

    def __call__(self, icon: object = None) -> None:
        if callable(self.action):
            self.action(icon, self)

    @property
    def text(self) -> str:
        return str(self._text(self)) if callable(self._text) else str(self._text)

    @property
    def checked(self) -> bool:
        return bool(self._checked(self)) if callable(self._checked) else bool(self._checked)

    @property
    def enabled(self) -> bool:
        return bool(self._enabled(self)) if callable(self._enabled) else bool(self._enabled)


class FakeMenu:
    """Minimal pystray.Menu double retaining its ordered FakeMenuItem list."""

    def __init__(self, *items: FakeMenuItem) -> None:
        self.items = list(items)


class FakeIcon:
    """Minimal pystray.Icon double capturing menu refreshes, notifications, and lifecycle."""

    def __init__(
        self,
        name: str,
        icon: object,
        title: str,
        menu: FakeMenu | None = None,
    ) -> None:
        self.name = name
        self.icon = icon
        self.title = title
        self.menu = menu
        self.update_menu_calls = 0
        self.notifications: list[tuple[str, str]] = []
        self.run_calls = 0
        self.stop_calls = 0
        self.stopped = threading.Event()

    def update_menu(self) -> None:
        self.update_menu_calls += 1

    def notify(self, message: str, title: str | None = None) -> None:
        self.notifications.append((message, title or self.title))

    def run(self, setup: Callable[[FakeIcon], object] | None = None) -> None:
        self.run_calls += 1
        if setup is not None:
            setup(self)

    def stop(self) -> None:
        self.stop_calls += 1
        self.stopped.set()


class FakeService:
    """Fake ModSyncService capturing control calls from ModSyncTrayApp."""

    def __init__(
        self,
        config: Config,
        *,
        on_status: StatusCallback | None = None,
        staging_dir: Path | None = None,
    ) -> None:
        self.config = config
        self.on_status = on_status
        self.staging_dir = staging_dir
        self.sync_requests = 0
        self.install_recommended_requests = 0
        self.reconfigured_configs: list[Config] = []
        self.reconfigured = threading.Event()
        self.stop_calls = 0

    def request_sync(self) -> None:
        self.sync_requests += 1

    def request_install_recommended(self) -> None:
        self.install_recommended_requests += 1

    def reconfigure(self, config: Config) -> None:
        self.config = config
        self.reconfigured_configs.append(config)
        self.request_sync()
        self.reconfigured.set()

    def stop(self) -> None:
        self.stop_calls += 1

    async def run(self) -> None:
        return None


def _find_menu_item(app: Any, label: str) -> FakeMenuItem:  # noqa: ANN401
    for item in app.icon.menu.items:
        if item.text == label:
            return item
    raise AssertionError(f"Menu item {label!r} not found")


@pytest.fixture
def tray_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Iterator[tuple[Any, Any, Config, Path]]:
    """Provide an isolated modsync_client.tray module backed by fake pystray and ModSyncService."""
    monkeypatch.setattr(sys, "platform", "linux")

    fake_pystray = types.ModuleType("pystray")
    fake_pystray.Icon = FakeIcon  # type: ignore[attr-defined]
    fake_pystray.Menu = FakeMenu  # type: ignore[attr-defined]
    fake_pystray.MenuItem = FakeMenuItem  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pystray", fake_pystray)

    orig_tray = sys.modules.pop("modsync_client.tray", None)
    try:
        tray_mod = importlib.import_module("modsync_client.tray")
        monkeypatch.setattr(tray_mod, "ModSyncService", FakeService)

        cfg = Config(server_url="https://mods.example", mods_dir=str(tmp_path / "mods"))
        cfg_path = tmp_path / "config.json"

        def _make_app() -> Any:  # noqa: ANN401
            return tray_mod.ModSyncTrayApp(cfg, cfg_path)

        yield tray_mod, _make_app, cfg, cfg_path
    finally:
        sys.modules.pop("modsync_client.tray", None)
        if orig_tray is not None:
            sys.modules["modsync_client.tray"] = orig_tray


def test_menu_status_item_is_disabled_and_reflects_status_text(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()
    status_item = app.icon.menu.items[0]

    assert status_item.enabled is False
    assert status_item.action is None
    assert status_item.text == "Status: Starting..."

    app.status_text = "Up to date"
    assert status_item.text == "Status: Up to date"


def test_menu_items_exclude_autostart_on_linux(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()

    labels = [item.text for item in app.icon.menu.items[1:]]

    assert labels == [
        "Sync Now",
        "Install Recommended Client Mods",
        "Open Mods Folder",
        "Configure...",
        "Check for Updates...",
        "Quit",
    ]


def test_menu_items_include_autostart_on_win32_with_checked_state(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(tray_mod, "is_windows_autostart_enabled", lambda: True)

    app = make_app()
    labels = [item.text for item in app.icon.menu.items[1:]]
    autostart_item = _find_menu_item(app, "Start with Windows")

    assert labels == [
        "Sync Now",
        "Install Recommended Client Mods",
        "Open Mods Folder",
        "Configure...",
        "Check for Updates...",
        "Start with Windows",
        "Quit",
    ]
    assert autostart_item.checked is True


def test_status_update_sets_status_icon_badge_and_updates_menu(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    badge_colors: list[str] = []
    monkeypatch.setattr(
        tray_mod,
        "make_badge_icon",
        lambda color: badge_colors.append(color) or f"badge:{color}",
    )
    app = make_app()

    app.service.on_status(SyncStatus.SYNCING, "Checking mods...", None)

    assert app.status == SyncStatus.SYNCING
    assert app.status_text == "Checking mods..."
    assert app.icon.icon == f"badge:{tray_mod.STATUS_COLORS[SyncStatus.SYNCING]}"
    assert badge_colors[-1] == tray_mod.STATUS_COLORS[SyncStatus.SYNCING]
    assert app.icon.update_menu_calls == 1


def test_status_update_truncates_long_tray_title(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    app = make_app()
    long_msg = "x" * (tray_mod.MAX_TRAY_TITLE_LENGTH + 40)

    app.service.on_status(SyncStatus.SYNCING, long_msg, None)

    assert len(app.icon.title) == tray_mod.MAX_TRAY_TITLE_LENGTH
    assert app.icon.title.startswith("ModSync - ")


def test_status_update_sanitizes_non_latin1_title_on_linux(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()

    app.service.on_status(SyncStatus.SYNCING, "Update \u2014 staged", None)

    app.icon.title.encode("latin-1")
    assert app.icon.title.startswith("ModSync - Update ")


def test_status_update_with_empty_result_does_not_notify(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()
    empty_res = SyncResult(status=SyncStatus.SYNCED, version="v1", mod_count=2)

    app.service.on_status(SyncStatus.SYNCED, "No changes", empty_res)

    assert app.icon.notifications == []


def test_status_update_deduplicates_notifications_for_same_status_and_version(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()
    added_res = SyncResult(
        status=SyncStatus.SYNCED,
        version="v2",
        mod_count=3,
        added=("create.jar",),
    )

    app.service.on_status(SyncStatus.SYNCED, "Added create.jar", added_res)
    app.service.on_status(SyncStatus.SYNCED, "Added create.jar again", added_res)

    assert app.icon.notifications == [("Added create.jar", "ModSync")]


def test_status_update_notifies_again_when_version_changes(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()
    v2_res = SyncResult(status=SyncStatus.SYNCED, version="v2", mod_count=3, added=("create.jar",))
    v3_res = SyncResult(status=SyncStatus.SYNCED, version="v3", mod_count=3, updated=("jei.jar",))

    app.service.on_status(SyncStatus.SYNCED, "Added create.jar", v2_res)
    app.service.on_status(SyncStatus.SYNCED, "Updated jei.jar", v3_res)

    assert app.icon.notifications == [
        ("Added create.jar", "ModSync"),
        ("Updated jei.jar", "ModSync"),
    ]


def test_menu_sync_now_requests_sync(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()

    _find_menu_item(app, "Sync Now")(app.icon)

    assert app.service.sync_requests == 1


def test_menu_install_recommended_requests_install(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()

    _find_menu_item(app, "Install Recommended Client Mods")(app.icon)

    assert app.service.install_recommended_requests == 1


def test_menu_open_folder_opens_mods_path(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, cfg, _ = tray_env
    opened_paths: list[Path] = []
    monkeypatch.setattr(tray_mod, "open_folder", opened_paths.append)
    app = make_app()

    _find_menu_item(app, "Open Mods Folder")(app.icon)

    assert opened_paths == [cfg.mods_path]


def test_menu_configure_cancelled_leaves_config_unchanged(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, cfg, _ = tray_env
    saved_configs: list[tuple[Config, Path]] = []
    monkeypatch.setattr(tray_mod, "save_config", lambda c, p: saved_configs.append((c, p)))
    monkeypatch.setattr(tray_mod, "prompt_config_gui", lambda _existing: None)
    app = make_app()

    _find_menu_item(app, "Configure...")(app.icon)

    assert app.config == cfg
    assert saved_configs == []
    assert app.service.reconfigured_configs == []


def test_menu_configure_confirmed_saves_and_reconfigures_service(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    tmp_path: Path,
) -> None:
    tray_mod, make_app, _, cfg_path = tray_env
    saved_configs: list[tuple[Config, Path]] = []
    new_cfg = Config(server_url="https://new.example", mods_dir=str(tmp_path / "new-mods"))
    monkeypatch.setattr(tray_mod, "save_config", lambda c, p: saved_configs.append((c, p)))
    monkeypatch.setattr(tray_mod, "prompt_config_gui", lambda _existing: new_cfg)
    app = make_app()

    _find_menu_item(app, "Configure...")(app.icon)

    assert app.config == new_cfg
    assert saved_configs == [(new_cfg, cfg_path)]
    assert app.service.reconfigured_configs == [new_cfg]
    assert app.service.sync_requests == 1


@pytest.mark.parametrize(
    ("initial_state", "expected_new_state"),
    [(False, True), (True, False)],
)
def test_menu_autostart_toggle_updates_setting_and_refreshes_menu(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    initial_state: bool,
    expected_new_state: bool,
) -> None:
    tray_mod, make_app, _, _ = tray_env
    autostart_calls: list[bool] = []
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(tray_mod, "is_windows_autostart_enabled", lambda: initial_state)
    monkeypatch.setattr(
        tray_mod,
        "set_windows_autostart",
        lambda enabled: autostart_calls.append(enabled) or enabled,
    )
    app = make_app()

    _find_menu_item(app, "Start with Windows")(app.icon)

    assert autostart_calls == [expected_new_state]
    assert app.icon.update_menu_calls == 1


def test_menu_check_updates_triggers_interactive_check(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()
    called = threading.Event()
    interactive_flags: list[bool] = []

    def _fake_check(*, interactive: bool) -> None:
        interactive_flags.append(interactive)
        called.set()

    monkeypatch.setattr(app, "_run_update_check", _fake_check)

    _find_menu_item(app, "Check for Updates...")(app.icon)

    assert called.wait(timeout=2.0)
    assert interactive_flags == [True]


def test_menu_quit_stops_service_and_icon(
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    _, make_app, _, _ = tray_env
    app = make_app()

    _find_menu_item(app, "Quit")(app.icon)

    assert app.service.stop_calls == 1
    assert app.icon.stop_calls == 1


def test_run_starts_worker_and_startup_update_check_then_stops_service_on_exit(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    worker_ran = threading.Event()
    update_checked = threading.Event()

    async def _fake_service_run(_self: FakeService) -> None:
        worker_ran.set()

    monkeypatch.setattr(FakeService, "run", _fake_service_run)
    monkeypatch.setattr(
        tray_mod,
        "check_for_update",
        lambda _ver: update_checked.set() or None,
    )
    app = make_app()

    app.run()

    assert app.icon.run_calls == 1
    assert worker_ran.wait(timeout=2.0)
    assert update_checked.wait(timeout=2.0)
    assert app.service.stop_calls == 1


def test_run_stops_and_joins_service_even_when_icon_run_raises(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    update_checked = threading.Event()
    monkeypatch.setattr(
        tray_mod,
        "check_for_update",
        lambda _ver: update_checked.set() or None,
    )
    app = make_app()

    def _fail_run(_setup: object = None) -> None:
        raise RuntimeError("tray backend failed")

    monkeypatch.setattr(app.icon, "run", _fail_run)

    with pytest.raises(RuntimeError, match="tray backend failed"):
        app.run()

    assert update_checked.wait(timeout=2.0)
    assert app.service.stop_calls == 1


def test_run_update_check_non_interactive_notifies_when_update_available(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    app = make_app()
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: make_sample_update())
    monkeypatch.setattr(
        app,
        "_prompt_update_dialog",
        lambda _upd: pytest.fail("_prompt_update_dialog must not run when interactive=False"),
    )
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda *_a, **_kw: pytest.fail("_show_info_dialog must not run when interactive=False"),
    )

    app._run_update_check(interactive=False)

    assert len(app.icon.notifications) == 1
    assert "9.9.9" in app.icon.notifications[0][0]
    assert app.icon.notifications[0][1] == "ModSync Update"


def test_run_update_check_non_interactive_silent_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    app = make_app()
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: None)
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda *_a, **_kw: pytest.fail("_show_info_dialog must not run when interactive=False"),
    )

    app._run_update_check(interactive=False)

    assert app.icon.notifications == []


def test_run_update_check_non_interactive_ignores_check_error(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    app = make_app()

    def _boom(_ver: str) -> UpdateInfo | None:
        raise RuntimeError("offline")

    monkeypatch.setattr(tray_mod, "check_for_update", _boom)
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda *_a, **_kw: pytest.fail("_show_info_dialog must not run when interactive=False"),
    )

    app._run_update_check(interactive=False)

    assert app.icon.notifications == []


def test_run_update_check_interactive_shows_info_when_up_to_date(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    dialogs: list[tuple[str, str, bool]] = []
    app = make_app()
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: None)
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda title, message, *, error=False: dialogs.append((title, message, error)),
    )

    app._run_update_check(interactive=True)

    assert len(dialogs) == 1
    assert dialogs[0][0] == "ModSync Update Check"
    assert __version__ in dialogs[0][1]
    assert dialogs[0][2] is False


def test_run_update_check_interactive_shows_error_on_check_failure(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    dialogs: list[tuple[str, str, bool]] = []
    app = make_app()

    def _boom(_ver: str) -> UpdateInfo | None:
        raise RuntimeError("network offline")

    monkeypatch.setattr(tray_mod, "check_for_update", _boom)
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda title, message, *, error=False: dialogs.append((title, message, error)),
    )

    app._run_update_check(interactive=True)

    assert len(dialogs) == 1
    assert dialogs[0][0] == "ModSync Update Check"
    assert "network offline" in dialogs[0][1]
    assert dialogs[0][2] is True


def test_run_update_check_interactive_declined_prompt_does_nothing(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    opened_urls: list[str] = []
    downloaded: list[UpdateInfo] = []
    app = make_app()
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: make_sample_update())
    monkeypatch.setattr(app, "_prompt_update_dialog", lambda _upd: False)
    monkeypatch.setattr(tray_mod.webbrowser, "open", opened_urls.append)
    monkeypatch.setattr(tray_mod, "download_and_apply_update", downloaded.append)

    app._run_update_check(interactive=True)

    assert opened_urls == []
    assert downloaded == []
    assert app.service.stop_calls == 0


def test_run_update_check_interactive_non_frozen_confirmed_opens_release_url(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    opened_urls: list[str] = []
    update = make_sample_update(html_url="https://github.com/org/repo/releases/tag/client-v9.9.9")
    app = make_app()
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: update)
    monkeypatch.setattr(app, "_prompt_update_dialog", lambda _upd: True)
    monkeypatch.setattr(tray_mod.webbrowser, "open", opened_urls.append)

    app._run_update_check(interactive=True)

    assert opened_urls == ["https://github.com/org/repo/releases/tag/client-v9.9.9"]
    assert app.service.stop_calls == 0


def test_run_update_check_interactive_frozen_confirmed_installs_and_relaunches(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    update = make_sample_update(asset_name="ModSync.exe")
    downloaded: list[UpdateInfo] = []
    relaunched: list[bool] = []
    app = make_app()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: update)
    monkeypatch.setattr(app, "_prompt_update_dialog", lambda _upd: True)
    monkeypatch.setattr(tray_mod, "download_and_apply_update", downloaded.append)
    monkeypatch.setattr(tray_mod, "relaunch_executable", lambda: relaunched.append(True))

    app._run_update_check(interactive=True)

    assert downloaded == [update]
    assert relaunched == [True]
    assert app.service.stop_calls == 1
    assert app.icon.stop_calls == 1


def test_run_update_check_interactive_frozen_download_failure_shows_error_dialog(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    update = make_sample_update(asset_name="ModSync.exe")
    dialogs: list[tuple[str, str, bool]] = []
    app = make_app()

    def _fail_download(_upd: UpdateInfo) -> Path:
        raise PermissionError("access denied")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(tray_mod, "check_for_update", lambda _ver: update)
    monkeypatch.setattr(app, "_prompt_update_dialog", lambda _upd: True)
    monkeypatch.setattr(tray_mod, "download_and_apply_update", _fail_download)
    monkeypatch.setattr(
        app,
        "_show_info_dialog",
        lambda title, message, *, error=False: dialogs.append((title, message, error)),
    )

    app._run_update_check(interactive=True)

    assert len(dialogs) == 1
    assert dialogs[0][0] == "ModSync Update Failed"
    assert "access denied" in dialogs[0][1]
    assert dialogs[0][2] is True
    assert app.service.stop_calls == 0
    assert app.icon.stop_calls == 0


class _FakePersistentTkRoot:
    """Minimal deterministic Tk root double running scheduled after() callbacks in mainloop()."""

    def __init__(self, *, timeout: float = 2.0) -> None:
        self.created_on_thread = threading.current_thread()
        self.withdraw_calls = 0
        self.destroy_calls = 0
        self.quit_calls = 0
        self.attributes_calls: list[tuple[object, ...]] = []
        self._timeout = timeout
        self._callbacks: queue.Queue[tuple[int, Callable[[], object]] | None] = queue.Queue()
        self._quit = False
        self._quit_event = threading.Event()

    def withdraw(self) -> None:
        self.withdraw_calls += 1

    def attributes(self, *args: object) -> None:
        self.attributes_calls.append(args)

    def update_idletasks(self) -> None:
        return None

    def after(self, delay_ms: int, callback: Callable[[], object]) -> str:
        self._callbacks.put((delay_ms, callback))
        return "after-id"

    def quit(self) -> None:
        self.quit_calls += 1
        self._quit = True
        self._quit_event.set()
        self._callbacks.put(None)

    def mainloop(self) -> None:
        deadline = time.monotonic() + self._timeout
        while not self._quit:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(
                    f"_FakePersistentTkRoot.mainloop() did not quit within {self._timeout}s"
                )
            try:
                entry = self._callbacks.get(timeout=remaining)
            except queue.Empty as exc:
                raise TimeoutError(
                    f"_FakePersistentTkRoot.mainloop() timed out after {self._timeout}s"
                ) from exc
            if entry is None:
                break
            delay_ms, cb = entry
            if delay_ms > 0:
                wait_s = min(delay_ms / 1000.0, 0.005, max(0.0, deadline - time.monotonic()))
                if self._quit_event.wait(timeout=wait_s):
                    break
            cb()

    def destroy(self) -> None:
        self.destroy_calls += 1


def _install_fake_tk_for_tray(
    monkeypatch: pytest.MonkeyPatch,
    *,
    askyesno_reply: bool = False,
) -> tuple[list[_FakePersistentTkRoot], list[tuple[str, object]]]:
    roots: list[_FakePersistentTkRoot] = []
    msgbox_calls: list[tuple[str, object]] = []

    def _make_root() -> _FakePersistentTkRoot:
        root = _FakePersistentTkRoot()
        roots.append(root)
        return root

    fake_tk = types.ModuleType("tkinter")
    fake_tk.Tk = _make_root  # type: ignore[attr-defined]

    fake_msg = types.ModuleType("tkinter.messagebox")
    fake_msg.askyesno = lambda title, _msg, parent=None: (  # type: ignore[attr-defined]
        msgbox_calls.append((str(title), parent)) or askyesno_reply
    )
    fake_msg.showinfo = lambda title, _msg, parent=None: msgbox_calls.append(  # type: ignore[attr-defined]
        (str(title), parent)
    )
    fake_msg.showerror = lambda title, _msg, parent=None: msgbox_calls.append(  # type: ignore[attr-defined]
        (str(title), parent)
    )
    fake_tk.messagebox = fake_msg  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "tkinter", fake_tk)
    monkeypatch.setitem(sys.modules, "tkinter.messagebox", fake_msg)
    return roots, msgbox_calls


def test_win32_run_decouples_tray_thread_and_runs_configure_on_main_thread(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    tmp_path: Path,
) -> None:
    tray_mod, make_app, _, cfg_path = tray_env
    startup_update_checked = threading.Event()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        tray_mod,
        "check_for_update",
        lambda _ver: startup_update_checked.set() or None,
    )
    roots, _ = _install_fake_tk_for_tray(monkeypatch)

    new_cfg = Config(server_url="https://reconfigured.example", mods_dir=str(tmp_path / "new-mods"))
    saved_configs: list[tuple[Config, Path]] = []
    monkeypatch.setattr(tray_mod, "save_config", lambda c, p: saved_configs.append((c, p)))

    dialog_entered = threading.Event()
    release_dialog = threading.Event()
    dialog_finished = threading.Event()
    tray_returned_before_dialog_finished = threading.Event()
    tray_threads: list[threading.Thread] = []
    dialog_threads: list[threading.Thread] = []
    dialog_parents: list[object] = []

    def _fake_prompt(existing: Config, *, parent: object = None) -> Config:
        assert existing is not None
        dialog_threads.append(threading.current_thread())
        dialog_parents.append(parent)
        dialog_entered.set()
        assert release_dialog.wait(timeout=2.0)
        dialog_finished.set()
        return new_cfg

    monkeypatch.setattr(tray_mod, "prompt_config_gui", _fake_prompt)
    app = make_app()

    def _fake_icon_run(_setup: object = None) -> None:
        app.icon.run_calls += 1
        tray_threads.append(threading.current_thread())
        configure_item = _find_menu_item(app, "Configure...")
        configure_item(app.icon)
        # Menu callback must return immediately without blocking the tray thread.
        assert not dialog_finished.is_set()
        tray_returned_before_dialog_finished.set()
        assert dialog_entered.wait(timeout=2.0)
        # Duplicate click while dialog is open must be ignored.
        configure_item(app.icon)
        release_dialog.set()
        assert app.service.reconfigured.wait(timeout=2.0)
        _find_menu_item(app, "Quit")(app.icon)
        assert app.icon.stopped.wait(timeout=2.0)

    monkeypatch.setattr(app.icon, "run", _fake_icon_run)

    app.run()

    assert startup_update_checked.wait(timeout=2.0)
    assert len(roots) == 1
    assert roots[0].withdraw_calls == 1
    assert roots[0].destroy_calls == 1
    assert tray_returned_before_dialog_finished.is_set()
    assert len(tray_threads) == 1
    assert tray_threads[0] is not threading.main_thread()
    assert dialog_threads == [threading.main_thread()]
    assert dialog_parents == [roots[0]]
    assert app.config == new_cfg
    assert saved_configs == [(new_cfg, cfg_path)]
    assert app.service.reconfigured_configs == [new_cfg]
    assert app.service.stop_calls >= 1


def test_win32_run_marshals_update_dialogs_from_worker_thread_onto_main_thread(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
    make_sample_update: Callable[..., UpdateInfo],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    monkeypatch.setattr(sys, "platform", "win32")
    roots, msgbox_calls = _install_fake_tk_for_tray(monkeypatch, askyesno_reply=True)

    update = make_sample_update(html_url="https://github.com/org/repo/releases/tag/client-v9.9.9")
    opened_urls: list[str] = []
    browser_opened = threading.Event()
    startup_update_checked = threading.Event()
    check_threads: list[threading.Thread] = []
    dialog_threads: list[threading.Thread] = []

    def _fake_check(_ver: str) -> UpdateInfo | None:
        if threading.current_thread().name == "modsync-startup-update-check":
            startup_update_checked.set()
            return None
        check_threads.append(threading.current_thread())
        return update

    def _fake_browser_open(url: str) -> bool:
        opened_urls.append(url)
        browser_opened.set()
        return True

    monkeypatch.setattr(tray_mod, "check_for_update", _fake_check)
    monkeypatch.setattr(tray_mod.webbrowser, "open", _fake_browser_open)
    app = make_app()
    orig_prompt = app._prompt_update_dialog

    def _spy_prompt(upd: UpdateInfo) -> bool:
        dialog_threads.append(threading.current_thread())
        return orig_prompt(upd)

    monkeypatch.setattr(app, "_prompt_update_dialog", _spy_prompt)

    def _fake_icon_run(_setup: object = None) -> None:
        app.icon.run_calls += 1
        _find_menu_item(app, "Check for Updates...")(app.icon)
        assert browser_opened.wait(timeout=2.0)
        _find_menu_item(app, "Quit")(app.icon)
        assert app.icon.stopped.wait(timeout=2.0)

    monkeypatch.setattr(app.icon, "run", _fake_icon_run)

    app.run()

    assert startup_update_checked.wait(timeout=2.0)
    assert len(roots) == 1
    assert check_threads
    assert check_threads[0] is not threading.main_thread()
    assert dialog_threads == [threading.main_thread()]
    assert msgbox_calls == [("ModSync Update Available", roots[0])]
    assert opened_urls == ["https://github.com/org/repo/releases/tag/client-v9.9.9"]
    assert roots[0].destroy_calls == 1


def test_win32_run_propagates_tray_thread_exception_and_cleans_up(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    startup_update_checked = threading.Event()
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        tray_mod,
        "check_for_update",
        lambda _ver: startup_update_checked.set() or None,
    )
    roots, _ = _install_fake_tk_for_tray(monkeypatch)
    app = make_app()

    def _fail_run(_setup: object = None) -> None:
        raise RuntimeError("win32 tray failed")

    monkeypatch.setattr(app.icon, "run", _fail_run)

    with pytest.raises(RuntimeError, match="win32 tray failed"):
        app.run()

    assert startup_update_checked.wait(timeout=2.0)
    assert len(roots) == 1
    assert roots[0].destroy_calls == 1
    assert app.service.stop_calls == 1


def test_linux_run_dispatches_configure_off_tray_callback_thread_and_ignores_duplicates(
    monkeypatch: pytest.MonkeyPatch,
    tray_env: tuple[Any, Any, Config, Path],
) -> None:
    tray_mod, make_app, _, _ = tray_env
    startup_update_checked = threading.Event()
    monkeypatch.setattr(
        tray_mod,
        "check_for_update",
        lambda _ver: startup_update_checked.set() or None,
    )

    dialog_entered = threading.Event()
    release_dialog = threading.Event()
    dialog_finished = threading.Event()
    dialog_threads: list[threading.Thread] = []

    def _fake_prompt(_existing: Config) -> None:
        dialog_threads.append(threading.current_thread())
        dialog_entered.set()
        assert release_dialog.wait(timeout=2.0)
        dialog_finished.set()
        return None

    monkeypatch.setattr(tray_mod, "prompt_config_gui", _fake_prompt)
    app = make_app()
    callback_returned_immediately = threading.Event()

    def _fake_icon_run(_setup: object = None) -> None:
        app.icon.run_calls += 1
        configure_item = _find_menu_item(app, "Configure...")
        configure_item(app.icon)
        assert not dialog_finished.is_set()
        callback_returned_immediately.set()
        assert dialog_entered.wait(timeout=2.0)
        configure_item(app.icon)
        release_dialog.set()
        assert dialog_finished.wait(timeout=2.0)

    monkeypatch.setattr(app.icon, "run", _fake_icon_run)

    app.run()

    assert startup_update_checked.wait(timeout=2.0)
    assert callback_returned_immediately.is_set()
    assert len(dialog_threads) == 1
    assert dialog_threads[0] is not threading.main_thread()
    dialog_threads[0].join(timeout=2.0)
    assert not dialog_threads[0].is_alive()
