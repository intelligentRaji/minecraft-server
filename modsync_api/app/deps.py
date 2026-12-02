"""Typed FastAPI dependency providers backed by app.state."""

from __future__ import annotations

from fastapi import HTTPException, status
from starlette.requests import HTTPConnection

from .config import Config
from .connection_manager import ConnectionManager
from .lockfile import LockfileGuard
from .manifest import ManifestStore


def get_config(conn: HTTPConnection) -> Config:
    return conn.app.state.config


def get_store(conn: HTTPConnection) -> ManifestStore:
    return conn.app.state.store


def get_manager(conn: HTTPConnection) -> ConnectionManager:
    return conn.app.state.manager


def get_lockfile_guard(conn: HTTPConnection) -> LockfileGuard:
    return conn.app.state.lockfile_guard


def require_lockfile_match(conn: HTTPConnection) -> None:
    """In strict mode, refuse to serve mods while modpack/ differs from the image's lockfile."""
    report = get_lockfile_guard(conn).report
    if report.blocking:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=report.summary())
