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

    def has_player_commented_on_issue(self, player_uuid: str, issue_number: int) -> bool:
        """Return True if player_uuid already posted an occurrence comment on issue_number."""
        with self.connection() as conn:
            row = conn.execute(
                "SELECT 1 FROM issue_duplicate_comments WHERE player_uuid = ? AND issue_number = ?",
                (player_uuid, issue_number),
            ).fetchone()
        return row is not None

    def count_duplicate_comments_for_issue(self, issue_number: int) -> int:
        """Return total recorded occurrence comments posted on issue_number."""
        with self.connection() as conn:
            row: sqlite3.Row | None = conn.execute(
                "SELECT COUNT(*) AS cnt FROM issue_duplicate_comments WHERE issue_number = ?",
                (issue_number,),
            ).fetchone()
        return int(row["cnt"]) if row is not None else 0

    def record_duplicate_comment(self, player_uuid: str, issue_number: int, *, commented_at: float) -> None:
        """Record that player_uuid posted an occurrence comment on issue_number."""
        with self.connection() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO issue_duplicate_comments (player_uuid, issue_number, commented_at)
                VALUES (?, ?, ?)
                """,
                (player_uuid, issue_number, commented_at),
            )

    def record_usage_event(self, player_uuid: str, event_type: str, *, created_at: float) -> None:
        """Persist a rate-limit usage event timestamp for player_uuid."""
        with self.connection() as conn:
            conn.execute(
                "INSERT INTO issue_usage_events (player_uuid, event_type, created_at) VALUES (?, ?, ?)",
                (player_uuid, event_type, created_at),
            )

    def get_latest_usage_timestamp(
        self,
        player_uuid: str,
        event_type: str,
        *,
        after: float,
    ) -> float | None:
        """Return the latest created_at > after for (player_uuid, event_type), or None."""
        with self.connection() as conn:
            row = conn.execute(
                """
                SELECT created_at
                FROM issue_usage_events
                WHERE player_uuid = ? AND event_type = ? AND created_at > ?
                ORDER BY created_at DESC
                LIMIT 1
                """,
                (player_uuid, event_type, after),
            ).fetchone()
        return float(row["created_at"]) if row is not None else None

    def list_player_usage_timestamps(
        self,
        player_uuid: str,
        event_type: str,
        *,
        after: float,
    ) -> list[float]:
        """Return ascending created_at timestamps > after for (player_uuid, event_type)."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT created_at
                FROM issue_usage_events
                WHERE player_uuid = ? AND event_type = ? AND created_at > ?
                ORDER BY created_at ASC
                """,
                (player_uuid, event_type, after),
            ).fetchall()
        return [float(row["created_at"]) for row in rows]

    def list_global_usage_timestamps(
        self,
        event_type: str,
        *,
        after: float,
    ) -> list[float]:
        """Return ascending created_at timestamps > after across all players for event_type."""
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT created_at
                FROM issue_usage_events
                WHERE event_type = ? AND created_at > ?
                ORDER BY created_at ASC
                """,
                (event_type, after),
            ).fetchall()
        return [float(row["created_at"]) for row in rows]

    def prune_usage_events(self, *, older_than: float) -> int:
        """Delete usage events with created_at <= older_than and return the number removed."""
        with self.connection() as conn:
            cursor = conn.execute(
                "DELETE FROM issue_usage_events WHERE created_at <= ?",
                (older_than,),
            )
        return int(cursor.rowcount)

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

            CREATE TABLE IF NOT EXISTS issue_usage_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                player_uuid TEXT NOT NULL,
                event_type TEXT NOT NULL,
                created_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_issue_usage_player_type_time
                ON issue_usage_events (player_uuid, event_type, created_at);

            CREATE INDEX IF NOT EXISTS idx_issue_usage_type_time
                ON issue_usage_events (event_type, created_at);

            CREATE TABLE IF NOT EXISTS issue_duplicate_comments (
                player_uuid TEXT NOT NULL,
                issue_number INTEGER NOT NULL,
                commented_at REAL NOT NULL,
                PRIMARY KEY (player_uuid, issue_number)
            );

            CREATE INDEX IF NOT EXISTS idx_issue_dup_comments_issue
                ON issue_duplicate_comments (issue_number);
            """
        )
        conn.commit()
