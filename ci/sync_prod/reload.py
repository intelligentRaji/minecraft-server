"""Production ModSync API reload trigger."""

from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path

from .fs import read_env_value

DEFAULT_RELOAD_URL = "http://127.0.0.1:8080/api/reload"
HTTP_TIMEOUT_SECONDS = 5.0


def trigger_prod_reload(prod_dir: Path, reload_url: str = DEFAULT_RELOAD_URL) -> str:
    """POST /api/reload on production modsync-api using MODSYNC_ADMIN_TOKEN from <prod-dir>/.env."""
    env_file = prod_dir / ".env"
    token = read_env_value(env_file, "MODSYNC_ADMIN_TOKEN")
    if not token:
        raise RuntimeError(f"MODSYNC_ADMIN_TOKEN not found or empty in {env_file}")

    req = urllib.request.Request(
        reload_url,
        data=b"",
        method="POST",
        headers={
            "User-Agent": "mc-sync-prod/1.0",
            "X-Admin-Token": token,
        },
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
            body = resp.read().decode("utf-8", errors="replace").strip()
            if resp.status < 200 or resp.status >= 300:
                raise RuntimeError(f"POST {reload_url} returned HTTP {resp.status}: {body}")
            return body
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"POST {reload_url} failed with HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"POST {reload_url} failed: {exc.reason}") from exc
