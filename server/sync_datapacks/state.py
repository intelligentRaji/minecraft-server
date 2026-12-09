"""Managed-datapacks ledger (`.mc-sync-datapacks.json`) and safe removal pruning."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from datapacks._bridge.files import atomic_write_bytes
from datapacks._bridge.models import SLUG_RE, format_pydantic_error
from datapacks._bridge.validation import render_canonical_json


class ManagedDatapacksState(BaseModel):
    """Ledger stored at `/data/.mc-sync-datapacks.json` (outside `world/datapacks/`)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = 1
    managed_slugs: list[str] = Field(default_factory=list)

    @field_validator("managed_slugs")
    @classmethod
    def _validate_slugs(cls, value: list[str]) -> list[str]:
        for slug in value:
            if not SLUG_RE.match(slug):
                raise ValueError(
                    f"Invalid managed datapack slug {slug!r} in state ledger."
                )
        return value


def load_managed_slugs(state_file: Path) -> set[str]:
    """Read previously managed datapack slugs from `state_file`."""
    if not state_file.exists():
        return set()
    if state_file.is_symlink() or not state_file.is_file():
        raise ValueError(f"Managed datapacks state path is not a regular file: {state_file}")

    try:
        parsed: object = json.loads(state_file.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Corrupt managed datapacks state file {state_file}: {exc}") from exc

    try:
        state = ManagedDatapacksState.model_validate(parsed)
    except ValidationError as exc:
        details = "; ".join(format_pydantic_error(exc, state_file.name))
        raise ValueError(f"Invalid managed datapacks state file: {details}") from exc

    return set(state.managed_slugs)


def save_managed_slugs(state_file: Path, slugs: set[str], *, dry_run: bool) -> None:
    """Persist the sorted managed datapack slugs atomically to `state_file`."""
    state = ManagedDatapacksState(managed_slugs=sorted(slugs))
    payload = render_canonical_json(state.model_dump())
    if not dry_run:
        atomic_write_bytes(state_file, payload)


def prune_removed_datapacks(
    world_datapacks_dir: Path,
    previously_managed: set[str],
    active_slugs: set[str],
    *,
    dry_run: bool,
) -> list[str]:
    """Delete managed datapack directories that are no longer active.

    Unmanaged/manual datapacks in `world_datapacks_dir` are never touched.
    """
    pruned: list[str] = []
    for slug in sorted(previously_managed - active_slugs):
        if not SLUG_RE.match(slug):
            raise ValueError(f"Refusing to prune invalid datapack slug: {slug!r}")
        target_dir = world_datapacks_dir / slug
        if target_dir.is_symlink():
            raise ValueError(f"Refusing to prune symlinked datapack directory: {target_dir}")
        if not target_dir.exists():
            continue
        if not target_dir.is_dir():
            raise ValueError(f"Expected directory for managed datapack '{slug}': {target_dir}")

        action = "Would prune (removed datapack)" if dry_run else "Pruned (removed datapack)"
        print(f"  [{action}] {slug}")
        if not dry_run:
            shutil.rmtree(target_dir)
        pruned.append(slug)

    return pruned
