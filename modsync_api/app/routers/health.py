"""Healthcheck endpoint."""

from __future__ import annotations

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse

from ..connection_manager import ConnectionManager
from ..deps import get_lockfile_guard, get_manager, get_store
from ..lockfile import LockfileGuard
from ..manifest import ManifestStore

router = APIRouter()


@router.get("/health")
async def health(
    store: Annotated[ManifestStore, Depends(get_store)],
    manager: Annotated[ConnectionManager, Depends(get_manager)],
    guard: Annotated[LockfileGuard, Depends(get_lockfile_guard)],
) -> JSONResponse:
    manifest = store.current
    report = guard.report
    if report.blocking:
        # Re-check while blocked so the container turns healthy as soon as modpack/ is synced.
        report = await asyncio.to_thread(guard.check, store)
    body: dict[str, Any] = {
        "status": "lockfile_mismatch" if report.blocking else "ok",
        "manifest_version": manifest.version,
        "mod_count": len(manifest.mods),
        "connected_clients": manager.client_count,
        "lockfile": report.to_dict(),
    }
    # 503 fails the container healthcheck, so mc-server (depends_on: service_healthy) does not start.
    code = status.HTTP_503_SERVICE_UNAVAILABLE if report.blocking else status.HTTP_200_OK
    return JSONResponse(content=body, status_code=code)
