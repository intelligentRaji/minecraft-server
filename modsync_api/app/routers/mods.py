"""Manifest, mod download, and reload endpoints."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from fastapi.responses import FileResponse, JSONResponse

from ..auth import require_admin_auth, require_client_auth
from ..config import Config
from ..connection_manager import ConnectionManager
from ..deps import get_config, get_lockfile_guard, get_manager, get_store, require_lockfile_match
from ..lockfile import LockfileGuard
from ..manifest import (
    ADMIN_MOD_DOWNLOAD_PREFIX,
    MOD_DOWNLOAD_PREFIX,
    SERVER_CATEGORIES,
    ManifestStore,
    compute_sha256,
    validate_jar_request,
)

JAR_CACHE_MAX_AGE_SECONDS = 3600
JAR_MEDIA_TYPE = "application/java-archive"
WS_EVENT_MODS_UPDATED = "mods_updated"

router = APIRouter()


def _format_etag(value: str) -> str:
    return f'"{value}"'


def _build_jar_response(jar_path: Path, sha256: str) -> FileResponse:
    return FileResponse(
        path=jar_path,
        media_type=JAR_MEDIA_TYPE,
        filename=jar_path.name,
        headers={
            "Cache-Control": f"public, max-age={JAR_CACHE_MAX_AGE_SECONDS}",
            "ETag": _format_etag(sha256),
        },
    )


@router.get("/api/manifest", dependencies=[Depends(require_client_auth), Depends(require_lockfile_match)])
async def get_manifest(
    store: Annotated[ManifestStore, Depends(get_store)],
    if_none_match: Annotated[str | None, Header()] = None,
) -> Response:
    manifest = store.current
    etag_value = f"{manifest.version}-{manifest.recommended_version}"
    etag = _format_etag(etag_value)
    if if_none_match is not None and if_none_match.strip() in {etag, etag_value}:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})

    return JSONResponse(
        content=manifest.to_dict(),
        headers={
            "ETag": etag,
            "Cache-Control": "no-cache",
        },
    )


# category is str (not ClientCategory) so invalid categories return 404 rather than 422
@router.get(
    f"{MOD_DOWNLOAD_PREFIX}/{{category}}/{{filename}}",
    dependencies=[Depends(require_client_auth), Depends(require_lockfile_match)],
)
async def download_mod(
    category: str,
    filename: str,
    config: Annotated[Config, Depends(get_config)],
    store: Annotated[ManifestStore, Depends(get_store)],
) -> FileResponse:
    jar_path = validate_jar_request(config.modpack_dir, category, filename)
    if jar_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mod file not found")

    entry = store.current.find_mod(category, filename)
    sha256 = entry.sha256 if entry is not None else await asyncio.to_thread(compute_sha256, jar_path)
    return _build_jar_response(jar_path, sha256)


@router.get(
    "/api/admin/server-manifest",
    dependencies=[Depends(require_admin_auth), Depends(require_lockfile_match)],
)
async def get_admin_server_manifest(
    store: Annotated[ManifestStore, Depends(get_store)],
) -> JSONResponse:
    manifest = await asyncio.to_thread(store.server_manifest)
    return JSONResponse(
        content=manifest.to_dict(),
        headers={"Cache-Control": "no-cache"},
    )


@router.get(
    f"{ADMIN_MOD_DOWNLOAD_PREFIX}/{{category}}/{{filename}}",
    dependencies=[Depends(require_admin_auth), Depends(require_lockfile_match)],
)
async def download_admin_mod(
    category: str,
    filename: str,
    config: Annotated[Config, Depends(get_config)],
) -> FileResponse:
    jar_path = validate_jar_request(
        config.modpack_dir,
        category,
        filename,
        allowed_categories=SERVER_CATEGORIES,
    )
    if jar_path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mod file not found")

    sha256 = await asyncio.to_thread(compute_sha256, jar_path)
    return _build_jar_response(jar_path, sha256)


@router.post("/api/reload", dependencies=[Depends(require_admin_auth)])
async def reload_manifest(
    store: Annotated[ManifestStore, Depends(get_store)],
    manager: Annotated[ConnectionManager, Depends(get_manager)],
    guard: Annotated[LockfileGuard, Depends(get_lockfile_guard)],
) -> JSONResponse:
    manifest, changed = await asyncio.to_thread(store.refresh)
    report = await asyncio.to_thread(guard.check, store)
    notified = 0
    # In strict mode clients would only get 503s, so they are not told about a mismatched modpack.
    if changed and not report.blocking:
        notified = await manager.broadcast(manifest.to_event(WS_EVENT_MODS_UPDATED))
    body: dict[str, Any] = {
        "changed": changed,
        "version": manifest.version,
        "mod_count": len(manifest.mods),
        "notified_clients": notified,
        "lockfile": report.to_dict(),
    }
    code = status.HTTP_409_CONFLICT if report.blocking else status.HTTP_200_OK
    return JSONResponse(content=body, status_code=code)
