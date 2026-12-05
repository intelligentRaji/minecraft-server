"""SQLite persistence layer with sqlite-vec and FTS5 bootstrap."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import sqlite_vec


@dataclass(frozen=True)
class SyncState:
    """Persisted incremental sync cursor for an external source."""

    key: str
    etag: str | None
    last_synced_at: str | None


class SidecarDatabase:
    """Thread-safe SQLite database wrapper loading sqlite-vec and managing schema."""

    def __init__(self, db_path: Path, *, embedding_dimensions: int) -> None:
        self._db_path = db_path
        self._embedding_dimensions = embedding_dimensions
        self._lock = threading.RLock()
        self._conn: sqlite3.Connection | None = None

    @property
    def is_initialized(self) -> bool:
        return self._conn is not None

    def initialize(self) -> None:
        """Open the SQLite connection, load sqlite-vec, and create tables if missing."""
        with self._lock:
            if self._conn is not None:
                return
            if str(self._db_path) != ":memory:":
                self._db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
            try:
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.execute("PRAGMA busy_timeout=5000;")
                conn.enable_load_extension(True)
                try:
                    sqlite_vec.load(conn)
                finally:
                    conn.enable_load_extension(False)

                self._create_schema(conn)
            except Exception:
                conn.close()
                raise
            self._conn = conn

    def close(self) -> None:
        """Close the active SQLite connection."""
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection]:
        """Yield the thread-safe SQLite connection inside an atomic transaction."""
        with self._lock:
            if self._conn is None:
                raise RuntimeError("SidecarDatabase.initialize() must be called before use.")
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def get_sync_state(self, key: str) -> SyncState | None:
        """Return the stored sync cursor for the given key, or None if never synced."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT key, etag, last_synced_at FROM sync_state WHERE key = ?",
                (key,),
            ).fetchone()
        if row is None:
            return None
        return SyncState(key=row["key"], etag=row["etag"], last_synced_at=row["last_synced_at"])

    def set_sync_state(self, key: str, *, etag: str | None, last_synced_at: str | None) -> None:
        """Upsert the incremental sync cursor for the given key."""
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO sync_state (key, etag, last_synced_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    etag = excluded.etag,
                    last_synced_at = excluded.last_synced_at
                """,
                (key, etag, last_synced_at),
            )

    def count_indexed_issues(self) -> int:
        """Return total number of GitHub issues stored in the local index."""
        with self.connection() as conn:
            row: sqlite3.Row | None = conn.execute("SELECT COUNT(*) AS cnt FROM github_issues").fetchone()
        return int(row["cnt"]) if row is not None else 0

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        dims = int(self._embedding_dimensions)
        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS github_issues (
                issue_number INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                body_summary TEXT NOT NULL,
                state TEXT NOT NULL,
                state_reason TEXT,
                labels_json TEXT NOT NULL,
                html_url TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                content_hash TEXT NOT NULL
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS github_issues_vec USING vec0(
                issue_number INTEGER PRIMARY KEY,
                embedding float[{dims}] distance_metric=cosine
            );

            CREATE VIRTUAL TABLE IF NOT EXISTS github_issues_fts USING fts5(
                issue_number UNINDEXED,
                title,
                body_summary,
                labels
            );

            CREATE TABLE IF NOT EXISTS sync_state (
                key TEXT PRIMARY KEY,
                etag TEXT,
                last_synced_at TEXT
            );
            """
        )
        conn.commit()
