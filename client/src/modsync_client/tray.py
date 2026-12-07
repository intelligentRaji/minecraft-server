"""System tray UI controller for ModSync."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import queue
import sys
import threading
import webbrowser
from collections.abc import Callable, Generator
from concurrent.futures import CancelledError, Future
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar, cast

import pystray

if TYPE_CHECKING:
    import tkinter as tk

from . import __version__
from .config import Config, save_config
from .desktop import (
    DEFAULT_STATUS_COLOR,
    STATUS_COLORS,
    is_windows_autostart_enabled,
    make_badge_icon,
    open_folder,
    set_windows_autostart,
)
from .onboarding import prompt_config_gui
from .syncer import SyncResult, SyncStatus
from .updater import (
    UpdateInfo,
    check_for_update,
    download_and_apply_update,
    relaunch_executable,
)
from .ws_client import ModSyncService

logger = logging.getLogger("modsync_client.tray")

MAX_TRAY_TITLE_LENGTH = 120
BG_THREAD_JOIN_TIMEOUT_SECONDS = 5
UI_QUEUE_POLL_MS = 50

_T = TypeVar("_T")
_UiTask = tuple[Callable[[], object], Future[object] | None]

__all__ = [
    "STATUS_COLORS",
    "ModSyncTrayApp",
    "is_windows_autostart_enabled",
    "make_badge_icon",
    "prompt_config_gui",
    "set_windows_autostart",
]


class ModSyncTrayApp:
    """Connects pystray UI with ModSyncService background asyncio loop."""

    def __init__(self, config: Config, config_path: Path) -> None:
        self.config = config
        self.config_path = config_path
        self.status = SyncStatus.IDLE
        self.status_text = "Starting..."
        self._last_notified_version: str | None = None
        self._ui_queue: queue.Queue[_UiTask | None] = queue.Queue()
        self._ui_loop_active = False
        self._tray_running = False
        self._tk_root: tk.Tk | None = None
        self._state_lock = threading.Lock()
        self._dialog_lock = threading.RLock()
        self._configure_active = False
        self._update_check_active = False
        self._stop_requested = threading.Event()

        self.service = ModSyncService(config, on_status=self._on_status_update)
        self.icon = pystray.Icon(
            "ModSync",
            make_badge_icon(STATUS_COLORS[SyncStatus.IDLE]),
            "ModSync",
            menu=self._build_menu(),
        )

    def _build_menu(self) -> pystray.Menu:
        items = [
            pystray.MenuItem(lambda _item: f"Status: {self.status_text}", None, enabled=False),
            pystray.MenuItem("Sync Now", self._on_sync_now),
            pystray.MenuItem("Install Recommended Client Mods", self._on_install_recommended),
            pystray.MenuItem("Open Mods Folder", self._on_open_folder),
            pystray.MenuItem("Configure...", self._on_configure),
            pystray.MenuItem("Check for Updates...", self._on_check_updates),
        ]
        if sys.platform == "win32":
            items.append(
                pystray.MenuItem(
                    "Start with Windows",
                    self._on_toggle_autostart,
                    checked=lambda _item: is_windows_autostart_enabled(),
                )
            )
        items.append(pystray.MenuItem("Quit", self._on_quit))
        return pystray.Menu(*items)

    def _notify_if_changed(self, message: str, result: SyncResult | None) -> None:
        if result is None or not (result.added or result.updated or result.removed):
            return
        notify_key = f"{result.status.value}:{result.version}"
        if self._last_notified_version == notify_key:
            return
        self._last_notified_version = notify_key
        with contextlib.suppress(Exception):
            self.icon.notify(message, "ModSync")

    def _on_status_update(
        self,
        status: SyncStatus,
        message: str,
        result: SyncResult | None,
    ) -> None:
        self.status = status
        self.status_text = message
        self.icon.icon = make_badge_icon(STATUS_COLORS.get(status, DEFAULT_STATUS_COLOR))
        title = f"ModSync - {message}"[:MAX_TRAY_TITLE_LENGTH]
        if sys.platform.startswith("linux"):
            # pystray._xorg sets WM_NAME via python-xlib latin-1 encoding.
            title = title.encode("latin-1", "replace").decode("latin-1")
        self.icon.title = title
        self.icon.update_menu()
        self._notify_if_changed(message, result)

    def _on_sync_now(self, _icon: object, _item: object) -> None:
        self.service.request_sync()

    def _on_install_recommended(self, _icon: object, _item: object) -> None:
        self.service.request_install_recommended()

    def _on_open_folder(self, _icon: object, _item: object) -> None:
        open_folder(self.config.mods_path)

    def _run_configure(self) -> None:
        try:
            with self._dialog_lock:
                updated = (
                    prompt_config_gui(self.config, parent=self._tk_root)
                    if self._tk_root is not None
                    else prompt_config_gui(self.config)
                )
            if updated is not None and not self._stop_requested.is_set():
                self.config = updated
                save_config(updated, self.config_path)
                self.service.reconfigure(updated)
        finally:
            with self._state_lock:
                self._configure_active = False

    def _on_configure(self, _icon: object, _item: object) -> None:
        with self._state_lock:
            if self._configure_active:
                logger.debug("Ignoring duplicate configure request while dialog is open")
                return
            self._configure_active = True

        if self._ui_loop_active:
            self._ui_queue.put((self._run_configure, None))
            return

        if self._tray_running:
            threading.Thread(
                target=self._run_configure,
                daemon=True,
                name="modsync-configure",
            ).start()
            return

        self._run_configure()

    def _on_toggle_autostart(self, _icon: object, _item: object) -> None:
        set_windows_autostart(not is_windows_autostart_enabled())
        self.icon.update_menu()

    @staticmethod
    def _create_persistent_tk_root() -> tk.Tk | None:
        try:
            import tkinter as tk

            root = tk.Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            root.update_idletasks()
            return root
        except Exception as exc:
            logger.debug("Persistent tkinter root unavailable: %s", exc)
            return None

    @contextlib.contextmanager
    def _tk_dialog_parent(self) -> Generator[tk.Tk]:
        import tkinter as tk

        if self._tk_root is not None:
            self._tk_root.attributes("-topmost", True)
            self._tk_root.update_idletasks()
            yield self._tk_root
            return

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        root.update_idletasks()
        try:
            yield root
        finally:
            root.destroy()

    def _execute_ui_task(self, task: _UiTask) -> None:
        fn, future = task
        try:
            with self._dialog_lock:
                result = fn()
        except Exception as exc:
            if future is not None:
                if not future.done():
                    future.set_exception(exc)
            else:
                logger.exception("Tray UI action failed")
        else:
            if future is not None and not future.done():
                future.set_result(result)

    def _cancel_pending_ui_tasks(self) -> None:
        while True:
            try:
                item = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            if item is not None:
                _, future = item
                if future is not None and not future.done():
                    future.cancel()

    def _call_on_ui_thread(self, fn: Callable[[], _T]) -> _T:
        if not self._ui_loop_active or threading.current_thread() is threading.main_thread():
            with self._dialog_lock:
                return fn()
        done: Future[object] = Future()
        self._ui_queue.put((fn, done))
        return cast(_T, done.result())

    def _prompt_update_dialog(self, update: UpdateInfo) -> bool:
        from tkinter import messagebox

        with self._tk_dialog_parent() as root:
            action = (
                "Download and install now?"
                if getattr(sys, "frozen", False)
                else "Open the release page?"
            )
            return bool(
                messagebox.askyesno(
                    "ModSync Update Available",
                    f"ModSync v{update.version} is available (you have v{__version__}).\n\n{action}",
                    parent=root,
                )
            )

    def _show_info_dialog(self, title: str, message: str, *, error: bool = False) -> None:
        from tkinter import messagebox

        with self._tk_dialog_parent() as root:
            if error:
                messagebox.showerror(title, message, parent=root)
            else:
                messagebox.showinfo(title, message, parent=root)

    def _prompt_update_dialog_ui(self, update: UpdateInfo) -> bool:
        try:
            return self._call_on_ui_thread(lambda: self._prompt_update_dialog(update))
        except CancelledError:
            return False

    def _show_info_dialog_ui(self, title: str, message: str, *, error: bool = False) -> None:
        with contextlib.suppress(CancelledError):
            self._call_on_ui_thread(lambda: self._show_info_dialog(title, message, error=error))

    def _run_update_check(self, *, interactive: bool) -> None:
        try:
            update = check_for_update(__version__)
        except Exception as exc:
            logger.warning("Update check failed: %s", exc)
            if interactive:
                self._show_info_dialog_ui(
                    "ModSync Update Check",
                    f"Could not check for updates:\n{exc}",
                    error=True,
                )
            return

        if update is None:
            if interactive:
                self._show_info_dialog_ui(
                    "ModSync Update Check",
                    f"You are running the latest version (v{__version__}).",
                )
            return

        if not interactive:
            with contextlib.suppress(Exception):
                self.icon.notify(
                    f"ModSync v{update.version} is available. Click 'Check for Updates...' to install.",
                    "ModSync Update",
                )
            return

        if not self._prompt_update_dialog_ui(update):
            return

        if not getattr(sys, "frozen", False):
            if update.html_url:
                webbrowser.open(update.html_url)
            return

        try:
            download_and_apply_update(update)
        except Exception as exc:
            logger.error("Failed to apply update: %s", exc)
            self._show_info_dialog_ui(
                "ModSync Update Failed",
                f"Could not install update v{update.version}:\n{exc}",
                error=True,
            )
            return

        relaunch_executable()
        self._request_shutdown()

    def _on_check_updates(self, _icon: object, _item: object) -> None:
        with self._state_lock:
            if self._update_check_active:
                logger.debug("Ignoring duplicate update check while one is already running")
                return
            self._update_check_active = True

        def _worker() -> None:
            try:
                self._run_update_check(interactive=True)
            finally:
                with self._state_lock:
                    self._update_check_active = False

        threading.Thread(
            target=_worker,
            daemon=True,
            name="modsync-update-check",
        ).start()

    def _request_shutdown(self) -> None:
        self._stop_requested.set()
        self.service.stop()
        self.icon.stop()
        if self._ui_loop_active:
            self._ui_queue.put(None)

    def _on_quit(self, _icon: object, _item: object) -> None:
        self._request_shutdown()

    def _drain_ui_queue(self) -> None:
        while not self._stop_requested.is_set():
            item = self._ui_queue.get()
            if item is None:
                break
            self._execute_ui_task(item)

    def _run_tk_ui_loop(self, root: tk.Tk) -> None:
        def _poll() -> None:
            stop_seen = False
            try:
                while True:
                    try:
                        item = self._ui_queue.get_nowait()
                    except queue.Empty:
                        break
                    if item is None:
                        stop_seen = True
                        break
                    self._execute_ui_task(item)
                    if self._stop_requested.is_set():
                        stop_seen = True
                        break
            finally:
                if stop_seen or self._stop_requested.is_set():
                    root.quit()
                else:
                    root.after(UI_QUEUE_POLL_MS, _poll)

        root.after(0, _poll)
        root.mainloop()

    def _run_win32_with_ui_loop(self) -> None:
        tray_error: list[BaseException] = []
        root = self._create_persistent_tk_root()
        self._tk_root = root
        self._ui_loop_active = True

        def _run_tray() -> None:
            try:
                self.icon.run()
            except BaseException as exc:
                tray_error.append(exc)
            finally:
                self._ui_queue.put(None)

        tray_thread = threading.Thread(target=_run_tray, daemon=True, name="modsync-tray")
        tray_thread.start()
        try:
            if root is not None:
                self._run_tk_ui_loop(root)
            else:
                self._drain_ui_queue()
        except KeyboardInterrupt:
            self._stop_requested.set()
            self.icon.stop()
        finally:
            self._ui_loop_active = False
            self._tk_root = None
            self._cancel_pending_ui_tasks()
            if root is not None:
                with contextlib.suppress(Exception):
                    root.destroy()
            if tray_thread.is_alive():
                self.icon.stop()
            tray_thread.join(timeout=BG_THREAD_JOIN_TIMEOUT_SECONDS)

        if tray_error:
            raise tray_error[0]

    def run(self) -> None:
        worker = threading.Thread(
            target=lambda: asyncio.run(self.service.run()),
            daemon=True,
            name="modsync-bg",
        )
        worker.start()
        threading.Thread(
            target=self._run_update_check,
            kwargs={"interactive": False},
            daemon=True,
            name="modsync-startup-update-check",
        ).start()
        self._tray_running = True
        try:
            if sys.platform == "win32":
                self._run_win32_with_ui_loop()
            else:
                self.icon.run()
        finally:
            self._tray_running = False
            self.service.stop()
            worker.join(timeout=BG_THREAD_JOIN_TIMEOUT_SECONDS)
