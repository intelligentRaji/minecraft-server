"""CLI argument parsing and entry point for server mod synchronization."""

from __future__ import annotations

import argparse
import os
import sys
import urllib.error

from . import api_client, fs, reconcile

DEFAULT_MODSYNC_URL = "http://modsync-api:8080"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Synchronize data/mods/ from modsync-api and trigger reload."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes without modifying files or calling /api/reload.",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Minecraft data directory containing mods/ (default: MC_DATA_DIR or /data).",
    )
    parser.add_argument(
        "--modsync-url",
        default=None,
        help=f"modsync-api base URL (default: MODSYNC_API_URL or {DEFAULT_MODSYNC_URL}).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Execute server mod synchronization against modsync-api and trigger reload."""
    args = parse_args(argv)

    modsync_url = (
        args.modsync_url
        if args.modsync_url is not None
        else os.environ.get("MODSYNC_API_URL", DEFAULT_MODSYNC_URL).strip() or DEFAULT_MODSYNC_URL
    )
    data_mods_dir = fs.resolve_data_mods_dir(args.data_dir)
    mode_label = "DRY-RUN" if args.dry_run else "SYNC"
    print(f"=== [{mode_label}] Synchronizing server mods ({modsync_url} -> {data_mods_dir}) ===")

    if not args.dry_run:
        try:
            api_client.check_modsync_health(modsync_url)
        except Exception as exc:
            print(
                f"ERROR: modsync-api is unavailable at {modsync_url} ({exc}); "
                "aborting mod sync so server mods never diverge from client manifest.",
                file=sys.stderr,
            )
            return 1

    admin_token = os.environ.get("MODSYNC_ADMIN_TOKEN", "").strip()
    try:
        updated, removed, unchanged = reconcile.sync_server_mods(
            modsync_url,
            admin_token,
            data_mods_dir,
            dry_run=args.dry_run,
        )
    except urllib.error.HTTPError as exc:
        print(f"ERROR: modsync-api server mod fetch failed with HTTP {exc.code}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"ERROR: Server mod sync failed ({exc})", file=sys.stderr)
        return 1

    print(f"=== [{mode_label}] Server mods: {updated} updated, {removed} removed, {unchanged} unchanged ===")

    if not args.dry_run:
        try:
            payload = api_client.trigger_modsync_reload(modsync_url, admin_token)
            print(
                f"[MODSYNC] Reloaded manifest: version={payload.get('version')} "
                f"(notified={payload.get('notified_clients', 0)} client(s))"
            )
        except urllib.error.HTTPError as exc:
            print(f"ERROR: modsync-api /api/reload failed with HTTP {exc.code}", file=sys.stderr)
            return 1
        except Exception as exc:
            print(f"ERROR: modsync-api /api/reload failed ({exc})", file=sys.stderr)
            return 1

    return 0
