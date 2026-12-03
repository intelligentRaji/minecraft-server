#!/usr/bin/env python3
"""
gdrive_utils.py - Common Google Drive utilities for minecraft-gdrive-sync skill scripts.
Provides reusable operations wrapping the gdrive CLI tool.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


def find_repo_root() -> Path:
    """Dynamically find the repository root."""
    p = Path(__file__).resolve().parent
    for parent in [p, *p.parents]:
        if (parent / "pyproject.toml").is_file() and (parent / "server" / "mods").is_dir():
            return parent
    raise RuntimeError("Could not determine repository root above gdrive_utils.py")


def find_modpack_dir(env: str = "prod", *, must_exist: bool = True) -> Path:
    """Resolve the modpack/ directory for 'prod' (default) or 'local'."""
    repo_root = find_repo_root()
    if env == "prod":
        prod_env = os.environ.get("MC_PROD_DIR", "").strip()
        prod_dir = Path(prod_env) if prod_env else repo_root / "deploy" / "prod"
        modpack_dir = prod_dir / "modpack"
    elif env == "local":
        local_env = os.environ.get("MC_LOCAL_DIR", "").strip()
        local_dir = Path(local_env) if local_env else repo_root / "deploy" / "local"
        modpack_dir = local_dir / "modpack"
    else:
        raise ValueError(f"Unknown env '{env}' (expected 'prod' or 'local').")

    if must_exist and not modpack_dir.is_dir():
        raise RuntimeError(f"Modpack directory does not exist for --env {env}: {modpack_dir}")
    return modpack_dir


class GDriveClient:
    """Reusable Google Drive client wrapping the gdrive CLI tool."""

    def __init__(self, binary_path: str = "gdrive") -> None:
        self.binary_path = binary_path

    def run_json(self, cmd: list[str]) -> object:
        full_cmd = [self.binary_path, *cmd, "--json"]
        res = subprocess.run(full_cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Command failed ({' '.join(full_cmd)}): {res.stderr.strip()}")
        try:
            return json.loads(res.stdout.strip()) if res.stdout.strip() else []
        except json.JSONDecodeError as err:
            raise RuntimeError(f"Failed to parse JSON output: {res.stdout.strip()}") from err

    def get_folder_id(self, name: str, parent_id: str | None = None) -> str | None:
        args = ["readonly", "search", "--name-exact", name, "--type", "folder"]
        if parent_id:
            args.extend(["--parent-id", parent_id])

        results = self.run_json(args)
        if results and isinstance(results, list):
            for item in results:
                if item.get("name") == name:
                    return item["id"]
        return None

    def get_or_create_folder(self, name: str, parent_id: str | None = None) -> str:
        folder_id = self.get_folder_id(name, parent_id=parent_id)
        if folder_id:
            return folder_id

        mkdir_cmd = [self.binary_path, "mutate", "mkdir", name]
        if parent_id:
            mkdir_cmd.extend(["--parent", parent_id])

        res = subprocess.run(mkdir_cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"mkdir failed for '{name}': {res.stderr.strip()}")

        out = res.stdout.strip()
        if "ID: " in out:
            return out.split("ID: ")[1].rstrip(")")
        raise RuntimeError(f"Unexpected response when creating folder '{name}': {out}")

    def list_files(self, parent_id: str) -> list[dict[str, Any]]:
        items = self.run_json(["readonly", "ls", parent_id, "--max", "0"])
        return items if isinstance(items, list) else []

    def get_grouped_files(self, parent_id: str, extension: str | None = None) -> dict[str, list[str]]:
        """Returns filename -> list of file_ids dictionary (preserving duplicates)."""
        items = self.list_files(parent_id)
        grouped: dict[str, list[str]] = {}
        for it in items:
            name = it.get("name", "")
            if extension is None or name.endswith(extension):
                grouped.setdefault(name, []).append(it["id"])
        return grouped

    def get_file_map(self, parent_id: str, extension: str | None = None) -> dict[str, str]:
        """Returns filename -> file_id dictionary."""
        return {name: ids[0] for name, ids in self.get_grouped_files(parent_id, extension=extension).items()}

    def trash_file(self, file_id: str, name: str = "", dry_run: bool = False) -> bool:
        label = name or file_id
        if dry_run:
            print(f"  [DRY-RUN] Would trash: {label} (ID: {file_id})")
            return True

        res = subprocess.run([self.binary_path, "mutate", "trash", file_id], capture_output=True, text=True)
        if res.returncode != 0:
            print(f"  [!] Failed to trash {label}: {res.stderr.strip()}", file=sys.stderr)
            return False
        print(f"  [-] Trashed on Drive: {label}")
        return True

    def upload_file(self, local_path: Path, parent_id: str, dry_run: bool = False) -> bool:
        if dry_run:
            print(f"  [DRY-RUN] Would upload: {local_path.name}")
            return True

        print(f"  [+] Uploading {local_path.name}...")
        res = subprocess.run(
            [self.binary_path, "mutate", "upload", str(local_path), "--parent", parent_id],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"  [!] Failed to upload {local_path.name}: {res.stderr.strip()}", file=sys.stderr)
            return False
        print(f"  [+] Uploaded successfully: {local_path.name}")
        return True

    def sync_directory(
        self,
        local_dir: Path,
        remote_folder_id: str,
        extension: str = ".jar",
        prune: bool = True,
        dry_run: bool = False,
    ) -> tuple[int, int]:
        """
        Synchronizes local directory with remote Google Drive folder.
        Returns (uploaded_count, trashed_count).
        """
        trashed_count = 0
        uploaded_count = 0

        local_files: dict[str, Path] = {}
        if local_dir.exists():
            local_files = {f.name: f for f in local_dir.iterdir() if f.is_file() and f.suffix == extension}

        remote_grouped = self.get_grouped_files(remote_folder_id, extension=extension)

        if prune:
            for r_name, r_ids in remote_grouped.items():
                if r_name not in local_files:
                    for r_id in r_ids:
                        if self.trash_file(r_id, name=r_name, dry_run=dry_run):
                            trashed_count += 1
                elif len(r_ids) > 1:
                    for dup_id in r_ids[1:]:
                        if self.trash_file(dup_id, name=f"{r_name} (duplicate)", dry_run=dry_run):
                            trashed_count += 1

        for l_name, l_path in sorted(local_files.items()):
            if l_name in remote_grouped:
                print(f"  [=] Already on Drive: {l_name}")
            else:
                if self.upload_file(l_path, remote_folder_id, dry_run=dry_run):
                    uploaded_count += 1

        return uploaded_count, trashed_count

    def get_web_url(self, folder_id: str) -> str | None:
        res = subprocess.run([self.binary_path, "readonly", "url", folder_id], stdout=subprocess.PIPE, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
        return None
