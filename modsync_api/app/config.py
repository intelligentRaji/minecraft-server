"""Environment-driven configuration for ModSync API."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from .lockfile import LOCKFILE_MODES, LockfileMode

DEFAULT_MODPACK_DIR = "/modpack"
DEFAULT_LOCKFILE = "/app/modpack.lock.json"
# Off when running from source; the Docker image sets MODSYNC_LOCKFILE_CHECK=strict.
DEFAULT_LOCKFILE_CHECK = "off"
DEFAULT_WS_PING_INTERVAL = "25.0"


def _parse_positive_float(env_name: str, default: str) -> float:
    raw = os.environ.get(env_name, default)
    value = float(raw)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{env_name} must be a finite number > 0, got {raw!r}")
    return value


def _parse_lockfile_mode(raw: str) -> LockfileMode:
    value = raw.strip().lower()
    if value not in LOCKFILE_MODES:
        raise ValueError(f"MODSYNC_LOCKFILE_CHECK must be one of {', '.join(LOCKFILE_MODES)}, got {raw!r}")
    return cast("LockfileMode", value)


@dataclass(frozen=True)
class Config:
    """Validated runtime configuration loaded from environment variables."""

    modpack_dir: Path
    admin_token: str
    client_token: str
    ws_ping_interval: float
    lockfile_check: LockfileMode = "off"
    lockfile_path: Path = Path(DEFAULT_LOCKFILE)

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            modpack_dir=Path(os.environ.get("MODPACK_DIR", DEFAULT_MODPACK_DIR)),
            admin_token=os.environ.get("MODSYNC_ADMIN_TOKEN", "").strip(),
            client_token=os.environ.get("MODSYNC_CLIENT_TOKEN", "").strip(),
            ws_ping_interval=_parse_positive_float("MODSYNC_WS_PING_INTERVAL", DEFAULT_WS_PING_INTERVAL),
            lockfile_check=_parse_lockfile_mode(os.environ.get("MODSYNC_LOCKFILE_CHECK", DEFAULT_LOCKFILE_CHECK)),
            lockfile_path=Path(os.environ.get("MODSYNC_LOCKFILE", DEFAULT_LOCKFILE)),
        )
