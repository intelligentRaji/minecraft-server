"""Tests for SidecarDatabase sqlite-vec initialization and sync cursor persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from mc_ai_sidecar.db import SidecarDatabase, SyncState


def test_database_requires_initialize_before_connection(tmp_path: Path) -> None:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=8)
    assert db.is_initialized is False
    with pytest.raises(RuntimeError, match="initialize"), db.connection():
        pass


def test_database_creates_tables_and_persists_sync_state(initialized_db: SidecarDatabase) -> None:
    assert initialized_db.is_initialized is True
    assert initialized_db.count_indexed_issues() == 0
    assert initialized_db.get_sync_state("github_issues") is None

    initialized_db.set_sync_state("github_issues", etag='W/"abc123"', last_synced_at="2026-12-04T00:00:00Z")
    assert initialized_db.get_sync_state("github_issues") == SyncState(
        key="github_issues",
        etag='W/"abc123"',
        last_synced_at="2026-12-04T00:00:00Z",
    )

    initialized_db.set_sync_state("github_issues", etag='W/"def456"', last_synced_at="2026-12-04T00:15:00Z")
    assert initialized_db.get_sync_state("github_issues") == SyncState(
        key="github_issues",
        etag='W/"def456"',
        last_synced_at="2026-12-04T00:15:00Z",
    )
