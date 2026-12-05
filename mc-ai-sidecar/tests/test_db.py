"""Direct unit tests for SidecarDatabase lifecycle, transactions, and sync cursor persistence."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from mc_ai_sidecar.db import SidecarDatabase, SyncState


def test_connection_before_initialize_raises_runtime_error(tmp_path: Path) -> None:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=9)

    assert db.is_initialized is False, "Expected fresh SidecarDatabase to be uninitialized"
    with pytest.raises(RuntimeError, match="initialize"), db.connection():
        pass


def test_initialize_creates_empty_schema_and_nested_parent_dir(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "dir" / "sidecar.db"
    db = SidecarDatabase(db_path, embedding_dimensions=9)
    try:
        db.initialize()
        assert db.is_initialized is True, "Expected DB initialized after initialize()"
        assert db_path.exists(), f"Expected SQLite file created at {db_path}"
        assert db.count_indexed_issues() == 0, "Expected empty github_issues table on fresh DB"
    finally:
        db.close()


def test_initialize_supports_in_memory_database() -> None:
    db = SidecarDatabase(Path(":memory:"), embedding_dimensions=9)
    try:
        db.initialize()
        assert db.is_initialized is True, "Expected :memory: DB to initialize cleanly"
        assert db.count_indexed_issues() == 0
    finally:
        db.close()


def test_initialize_is_idempotent(initialized_db: SidecarDatabase) -> None:
    initialized_db.set_sync_state("github_issues", etag='W/"keep"', last_synced_at="2026-12-04T00:00:00Z")

    initialized_db.initialize()

    assert initialized_db.get_sync_state("github_issues") == SyncState(
        key="github_issues",
        etag='W/"keep"',
        last_synced_at="2026-12-04T00:00:00Z",
    ), "Calling initialize() twice should preserve existing connection and state"


def test_close_resets_initialized_state_and_is_idempotent(tmp_path: Path) -> None:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=9)
    db.initialize()

    db.close()
    db.close()

    assert db.is_initialized is False, "Expected is_initialized=False after close()"
    with pytest.raises(RuntimeError, match="initialize"), db.connection():
        pass


def test_initialize_closes_connection_when_schema_creation_fails(tmp_path: Path) -> None:
    db = SidecarDatabase(tmp_path / "bad.db", embedding_dimensions=0)

    with pytest.raises(sqlite3.OperationalError):
        db.initialize()

    assert db.is_initialized is False, "Expected DB to remain uninitialized after failed schema creation"


def test_connection_rolls_back_transaction_on_exception(initialized_db: SidecarDatabase) -> None:
    def _insert_then_fail() -> None:
        with initialized_db.connection() as conn:
            conn.execute(
                "INSERT INTO sync_state (key, etag, last_synced_at) VALUES (?, ?, ?)",
                ("rollback_test", 'W/"temp"', "2026-12-04T00:00:00Z"),
            )
            raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        _insert_then_fail()

    state = initialized_db.get_sync_state("rollback_test")
    assert state is None, f"Expected failed transaction to roll back, found persisted state: {state}"


def test_get_sync_state_returns_none_when_missing(initialized_db: SidecarDatabase) -> None:
    state = initialized_db.get_sync_state("github_issues")

    assert state is None, f"Expected None for absent sync key, got {state}"


def test_set_sync_state_inserts_cursor(initialized_db: SidecarDatabase) -> None:
    initialized_db.set_sync_state("github_issues", etag='W/"abc123"', last_synced_at="2026-12-04T00:00:00Z")

    state = initialized_db.get_sync_state("github_issues")
    assert state == SyncState(
        key="github_issues",
        etag='W/"abc123"',
        last_synced_at="2026-12-04T00:00:00Z",
    ), f"Unexpected inserted SyncState: {state}"


def test_set_sync_state_updates_existing_cursor(initialized_db: SidecarDatabase) -> None:
    initialized_db.set_sync_state("github_issues", etag='W/"abc123"', last_synced_at="2026-12-04T00:00:00Z")

    initialized_db.set_sync_state("github_issues", etag='W/"def456"', last_synced_at="2026-12-04T00:15:00Z")

    state = initialized_db.get_sync_state("github_issues")
    assert state == SyncState(
        key="github_issues",
        etag='W/"def456"',
        last_synced_at="2026-12-04T00:15:00Z",
    ), f"Expected SyncState to be overwritten on conflict, got {state}"
