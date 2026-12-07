"""Hybrid sqlite-vec + FTS5 BM25 search index for repository GitHub issues."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingProvider, EmbeddingVector

MAX_BODY_SUMMARY_CHARS = 1500
FTS_TOKEN_PATTERN = re.compile(r"\w+")
DEFAULT_RRF_K = 60
CANDIDATE_POOL_MULTIPLIER = 4
MIN_CANDIDATE_POOL_SIZE = 20
OPEN_STATE_TIEBREAK_BONUS = 1e-4

type IssueLabels = tuple[str, ...]


@dataclass(frozen=True)
class IndexedIssue:
    """Normalized GitHub issue record stored in the local hybrid index."""

    issue_number: int
    title: str
    body_summary: str
    state: str
    labels: IssueLabels
    html_url: str
    updated_at: str
    state_reason: str | None = None


@dataclass(frozen=True)
class IssueSearchHit:
    """Candidate issue returned by hybrid semantic + keyword retrieval."""

    issue: IndexedIssue
    rrf_score: float
    vector_distance: float | None = None
    fts_rank: float | None = None


@dataclass(frozen=True)
class _PendingIssueUpsert:
    """Internal pairing of an issue record with its computed content hash."""

    issue: IndexedIssue
    content_hash: str


@dataclass(frozen=True)
class _UpsertPartition:
    """Issues split into rows requiring re-embedding vs. metadata-only updates."""

    to_embed: list[_PendingIssueUpsert]
    metadata_only: list[_PendingIssueUpsert]


@dataclass(frozen=True)
class _RankedCandidate:
    """Internal search result from either the vector or FTS5 branch."""

    issue_number: int
    metric: float


@dataclass(frozen=True)
class _CandidateBatch:
    """Raw vector and FTS5 candidates loaded alongside their issue metadata."""

    vec_candidates: list[_RankedCandidate]
    fts_candidates: list[_RankedCandidate]
    issues_by_num: dict[int, IndexedIssue]


type IssueSearchHits = list[IssueSearchHit]


def summarize_body(body: str | None, *, max_chars: int = MAX_BODY_SUMMARY_CHARS) -> str:
    """Normalize whitespace and truncate raw GitHub Markdown for compact embedding and storage."""
    if not body:
        return ""
    cleaned = re.sub(r"\s+", " ", body).strip()
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 3].rstrip() + "..."


def compute_content_hash(title: str, body_summary: str, labels: Sequence[str]) -> str:
    """Compute a stable SHA-256 digest of searchable issue text to skip unchanged re-embeddings."""
    payload = f"{title}\n{body_summary}\n{','.join(sorted(labels))}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def serialize_float32(vector: Sequence[float]) -> bytes:
    """Pack a sequence of floats into little-endian float32 bytes for sqlite-vec."""
    return struct.pack(f"<{len(vector)}f", *vector)


def build_fts_query(raw_query: str) -> str | None:
    """Convert raw user chat text into a safe FTS5 OR-query without syntax errors."""
    seen: set[str] = set()
    tokens: list[str] = []
    for match in FTS_TOKEN_PATTERN.findall(raw_query.lower()):
        if len(match) < 2 or match in seen:
            continue
        seen.add(match)
        tokens.append(f'"{match}"')
    if not tokens:
        return None
    return " OR ".join(tokens)


def _format_embedding_text(issue: IndexedIssue) -> str:
    label_text = f"Labels: {', '.join(issue.labels)}\n" if issue.labels else ""
    return f"{issue.title}\n{label_text}{issue.body_summary}".strip()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _parse_iso_datetime(value: str) -> datetime | None:
    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    except ValueError:
        return None


class HybridIssueIndex:
    """Manages upserting GitHub issues and running Reciprocal Rank Fusion hybrid retrieval."""

    def __init__(self, db: SidecarDatabase, embedder: EmbeddingProvider) -> None:
        self._db = db
        self._embedder = embedder

    @property
    def db(self) -> SidecarDatabase:
        """Return the underlying SidecarDatabase backing this index."""
        return self._db

    async def upsert_issues(self, issues: Sequence[IndexedIssue]) -> int:
        """Upsert issues into SQLite, re-embedding only rows whose searchable content changed.

        Returns the number of issues embedded (inserted or content-updated).
        """
        if not issues:
            return 0

        partition = self._partition_upserts(issues)
        vectors = await self._embed_upserts(partition.to_embed)

        with self._db.connection() as conn:
            for entry in partition.metadata_only:
                self._update_metadata_row(conn, entry.issue)
            for entry, vec in zip(partition.to_embed, vectors, strict=True):
                self._upsert_indexed_row(conn, entry, vec)

        return len(partition.to_embed)

    def delete_issue(self, issue_number: int) -> bool:
        """Remove an issue from metadata, vector, and FTS5 tables; return True if a row existed."""
        with self._db.connection() as conn:
            cursor = conn.execute("DELETE FROM github_issues WHERE issue_number = ?", (issue_number,))
            conn.execute("DELETE FROM github_issues_vec WHERE issue_number = ?", (issue_number,))
            conn.execute("DELETE FROM github_issues_fts WHERE issue_number = ?", (issue_number,))
        return cursor.rowcount > 0

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        closed_window_days: int = 30,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> IssueSearchHits:
        """Run hybrid sqlite-vec cosine + FTS5 BM25 search fused with Reciprocal Rank Fusion."""
        if top_k <= 0 or not query.strip() or self._db.count_indexed_issues() == 0:
            return []

        query_vec = await self._embed_query(query)
        batch = self._fetch_candidates(
            query_vec=query_vec,
            fts_query=build_fts_query(query),
            candidate_limit=max(top_k * CANDIDATE_POOL_MULTIPLIER, MIN_CANDIDATE_POOL_SIZE),
        )
        if not batch.issues_by_num:
            return []

        closed_cutoff = _utc_now() - timedelta(days=closed_window_days)
        hits = self._fuse_candidates(batch, closed_cutoff=closed_cutoff, rrf_k=rrf_k)
        return hits[:top_k]

    def _partition_upserts(self, issues: Sequence[IndexedIssue]) -> _UpsertPartition:
        existing_hashes = self._fetch_existing_hashes([issue.issue_number for issue in issues])
        to_embed: list[_PendingIssueUpsert] = []
        metadata_only: list[_PendingIssueUpsert] = []

        for issue in issues:
            content_hash = compute_content_hash(issue.title, issue.body_summary, issue.labels)
            entry = _PendingIssueUpsert(issue=issue, content_hash=content_hash)
            if existing_hashes.get(issue.issue_number) == content_hash:
                metadata_only.append(entry)
            else:
                to_embed.append(entry)
        return _UpsertPartition(to_embed=to_embed, metadata_only=metadata_only)

    async def _embed_upserts(self, entries: Sequence[_PendingIssueUpsert]) -> EmbeddingBatch:
        if not entries:
            return []
        texts = [_format_embedding_text(entry.issue) for entry in entries]
        vectors = await self._embedder.embed_documents(texts)
        for vec in vectors:
            if len(vec) != self._embedder.dimensions:
                raise ValueError(f"Expected embedding length {self._embedder.dimensions}, got {len(vec)}.")
        return vectors

    async def _embed_query(self, query: str) -> EmbeddingVector:
        query_vec = await self._embedder.embed_query(query)
        if len(query_vec) != self._embedder.dimensions:
            raise ValueError(f"Expected query embedding length {self._embedder.dimensions}, got {len(query_vec)}.")
        return query_vec

    @staticmethod
    def _update_metadata_row(conn: sqlite3.Connection, issue: IndexedIssue) -> None:
        conn.execute(
            """
            UPDATE github_issues
            SET state = ?, state_reason = ?, labels_json = ?, html_url = ?, updated_at = ?
            WHERE issue_number = ?
            """,
            (
                issue.state,
                issue.state_reason,
                json.dumps(list(issue.labels)),
                issue.html_url,
                issue.updated_at,
                issue.issue_number,
            ),
        )

    @staticmethod
    def _upsert_indexed_row(
        conn: sqlite3.Connection,
        entry: _PendingIssueUpsert,
        vec: EmbeddingVector,
    ) -> None:
        issue = entry.issue
        labels_json = json.dumps(list(issue.labels))
        labels_text = " ".join(issue.labels)
        conn.execute(
            """
            INSERT INTO github_issues (
                issue_number, title, body_summary, state, state_reason,
                labels_json, html_url, updated_at, content_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(issue_number) DO UPDATE SET
                title = excluded.title,
                body_summary = excluded.body_summary,
                state = excluded.state,
                state_reason = excluded.state_reason,
                labels_json = excluded.labels_json,
                html_url = excluded.html_url,
                updated_at = excluded.updated_at,
                content_hash = excluded.content_hash
            """,
            (
                issue.issue_number,
                issue.title,
                issue.body_summary,
                issue.state,
                issue.state_reason,
                labels_json,
                issue.html_url,
                issue.updated_at,
                entry.content_hash,
            ),
        )
        conn.execute("DELETE FROM github_issues_vec WHERE issue_number = ?", (issue.issue_number,))
        conn.execute(
            "INSERT INTO github_issues_vec (issue_number, embedding) VALUES (?, ?)",
            (issue.issue_number, serialize_float32(vec)),
        )
        conn.execute("DELETE FROM github_issues_fts WHERE issue_number = ?", (issue.issue_number,))
        conn.execute(
            """
            INSERT INTO github_issues_fts (issue_number, title, body_summary, labels)
            VALUES (?, ?, ?, ?)
            """,
            (issue.issue_number, issue.title, issue.body_summary, labels_text),
        )

    def _fetch_candidates(
        self,
        *,
        query_vec: EmbeddingVector,
        fts_query: str | None,
        candidate_limit: int,
    ) -> _CandidateBatch:
        with self._db.connection() as conn:
            vec_rows = conn.execute(
                """
                SELECT issue_number, distance
                FROM github_issues_vec
                WHERE embedding MATCH ? AND k = ?
                ORDER BY distance ASC
                """,
                (serialize_float32(query_vec), candidate_limit),
            ).fetchall()

            fts_rows = (
                conn.execute(
                    """
                    SELECT issue_number, bm25(github_issues_fts) AS rank
                    FROM github_issues_fts
                    WHERE github_issues_fts MATCH ?
                    ORDER BY rank ASC
                    LIMIT ?
                    """,
                    (fts_query, candidate_limit),
                ).fetchall()
                if fts_query
                else []
            )

            vec_candidates = [
                _RankedCandidate(issue_number=int(r["issue_number"]), metric=float(r["distance"])) for r in vec_rows
            ]
            fts_candidates = [
                _RankedCandidate(issue_number=int(r["issue_number"]), metric=float(r["rank"])) for r in fts_rows
            ]
            candidate_numbers = list(
                dict.fromkeys([c.issue_number for c in vec_candidates] + [c.issue_number for c in fts_candidates])
            )
            if not candidate_numbers:
                return _CandidateBatch(vec_candidates=[], fts_candidates=[], issues_by_num={})

            placeholders = ", ".join("?" for _ in candidate_numbers)
            issue_rows = conn.execute(
                f"""
                SELECT issue_number, title, body_summary, state, state_reason, labels_json, html_url, updated_at
                FROM github_issues
                WHERE issue_number IN ({placeholders})
                """,
                candidate_numbers,
            ).fetchall()

        issues_by_num = {
            int(row["issue_number"]): IndexedIssue(
                issue_number=int(row["issue_number"]),
                title=row["title"],
                body_summary=row["body_summary"],
                state=row["state"],
                state_reason=row["state_reason"],
                labels=tuple(json.loads(row["labels_json"])),
                html_url=row["html_url"],
                updated_at=row["updated_at"],
            )
            for row in issue_rows
        }
        return _CandidateBatch(
            vec_candidates=vec_candidates,
            fts_candidates=fts_candidates,
            issues_by_num=issues_by_num,
        )

    def _fuse_candidates(
        self,
        batch: _CandidateBatch,
        *,
        closed_cutoff: datetime,
        rrf_k: int,
    ) -> IssueSearchHits:
        eligible_vec = [
            c
            for c in batch.vec_candidates
            if (issue := batch.issues_by_num.get(c.issue_number)) is not None
            and self._is_eligible(issue, closed_cutoff)
        ]
        eligible_fts = [
            c
            for c in batch.fts_candidates
            if (issue := batch.issues_by_num.get(c.issue_number)) is not None
            and self._is_eligible(issue, closed_cutoff)
        ]

        scores: dict[int, float] = {}
        vec_distances: dict[int, float] = {}
        fts_ranks: dict[int, float] = {}

        for rank_idx, candidate in enumerate(eligible_vec, start=1):
            scores[candidate.issue_number] = scores.get(candidate.issue_number, 0.0) + (1.0 / (rrf_k + rank_idx))
            vec_distances[candidate.issue_number] = candidate.metric

        for rank_idx, candidate in enumerate(eligible_fts, start=1):
            scores[candidate.issue_number] = scores.get(candidate.issue_number, 0.0) + (1.0 / (rrf_k + rank_idx))
            fts_ranks[candidate.issue_number] = candidate.metric

        hits: IssueSearchHits = []
        for num, score in scores.items():
            issue = batch.issues_by_num[num]
            adjusted_score = score + (OPEN_STATE_TIEBREAK_BONUS if issue.state == "open" else 0.0)
            hits.append(
                IssueSearchHit(
                    issue=issue,
                    rrf_score=adjusted_score,
                    vector_distance=vec_distances.get(num),
                    fts_rank=fts_ranks.get(num),
                )
            )

        hits.sort(key=lambda h: (-h.rrf_score, h.issue.issue_number))
        return hits

    def _fetch_existing_hashes(self, issue_numbers: Sequence[int]) -> dict[int, str]:
        placeholders = ", ".join("?" for _ in issue_numbers)
        with self._db.connection() as conn:
            rows = conn.execute(
                f"SELECT issue_number, content_hash FROM github_issues WHERE issue_number IN ({placeholders})",
                list(issue_numbers),
            ).fetchall()
        return {int(row["issue_number"]): str(row["content_hash"]) for row in rows}

    @staticmethod
    def _is_eligible(issue: IndexedIssue, closed_cutoff: datetime) -> bool:
        if issue.state == "open":
            return True
        updated_dt = _parse_iso_datetime(issue.updated_at)
        if updated_dt is None:
            return False
        return updated_dt >= closed_cutoff
