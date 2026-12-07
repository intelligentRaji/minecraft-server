"""Unit tests for ModSyncService lifecycle and thread-safe event signaling."""

from __future__ import annotations

import asyncio
from pathlib import Path

from modsync_client.config import Config
from modsync_client.ws_client import ModSyncService


def test_service_signal_methods_are_safe_when_event_loop_is_closed(tmp_path: Path) -> None:
    """Repeated stop() and sync triggers must not raise RuntimeError after asyncio.run() closes."""
    cfg = Config(server_url="https://mods.example", mods_dir=str(tmp_path / "mods"))
    service = ModSyncService(cfg, staging_dir=tmp_path / "staging")

    loop = asyncio.new_event_loop()
    try:
        service._loop = loop
        service._stop_event = asyncio.Event()
        service._sync_event = asyncio.Event()
        service._recommended_event = asyncio.Event()
    finally:
        loop.close()

    # Must not raise RuntimeError("Event loop is closed").
    service.stop()
    service.request_sync()
    service.request_install_recommended()
    service.syncer.close()


def test_service_stop_is_idempotent_after_run_exits(tmp_path: Path) -> None:
    """Calling stop() again after ModSyncService.run() exits clears loop cleanly without error."""
    cfg = Config(server_url="https://mods.example", mods_dir=str(tmp_path / "mods"))
    service = ModSyncService(cfg, staging_dir=tmp_path / "staging")

    async def _noop_sync(_reason: str) -> None:
        service.stop()

    async def _noop_loop() -> None:
        return None

    service._perform_sync = _noop_sync  # type: ignore[method-assign]
    service._ws_loop = _noop_loop  # type: ignore[method-assign]
    service._poll_and_stage_loop = _noop_loop  # type: ignore[method-assign]

    asyncio.run(service.run())

    assert service._loop is None
    service.stop()
    service.request_sync()
    service.request_install_recommended()
