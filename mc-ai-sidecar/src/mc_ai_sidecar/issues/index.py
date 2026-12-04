"""Hybrid sqlite-vec + FTS5 BM25 search index for repository GitHub issues."""

from __future__ import annotations

import hashlib
import json
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingProvider

MAX_BODY_SUMMARY_CHARS = 1500
FTS_TOKEN_PATTERN = re.compile(r"\w+")
DEFAULT_RRF_K = 60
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
class _RankedCandidate:
    """Internal search result from either the vector or FTS5 branch."""

    issue_number: int
    metric: float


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

    async def upsert_issues(self, issues: Sequence[IndexedIssue]) -> int:
        """Upsert issues into SQLite, re-embedding only rows whose searchable content changed.

        Returns the number of issues embedded (inserted or content-updated).
        """
        if not issues:
            return 0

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

        vectors: EmbeddingBatch = []
        if to_embed:
            texts = [_format_embedding_text(entry.issue) for entry in to_embed]
            vectors = await self._embedder.embed_documents(texts)
            for vec in vectors:
                if len(vec) != self._embedder.dimensions:
                    raise ValueError(
                        f"Expected embedding length {self._embedder.dimensions}, got {len(vec)}."
                    )

        with self._db.connection() as conn:
            for entry in metadata_only:
                issue = entry.issue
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

            for entry, vec in zip(to_embed, vectors, strict=True):
                issue = entry.issue
                content_hash = entry.content_hash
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
                        content_hash,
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

        return len(to_embed)

    async def search(
        self,
        query: str,
        *,
        top_k: int = 5,
        closed_window_days: int = 30,
        now: datetime | None = None,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> IssueSearchHits:
        """Run hybrid sqlite-vec cosine + FTS5 BM25 search fused with Reciprocal Rank Fusion."""
        if top_k <= 0 or not query.strip():
            return []

        if self._db.count_indexed_issues() == 0:
            return []

        query_vec = await self._embedder.embed_query(query)
        if len(query_vec) != self._embedder.dimensions:
            raise ValueError(
                f"Expected query embedding length {self._embedder.dimensions}, got {len(query_vec)}."
            )

        candidate_limit = max(top_k * 4, 20)
        fts_query = build_fts_query(query)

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

            candidate_numbers = list(
                dict.fromkeys(
                    [int(r["issue_number"]) for r in vec_rows] + [int(r["issue_number"]) for r in fts_rows]
                )
            )
            if not candidate_numbers:
                return []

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

        reference_now = now or datetime.now(UTC)
        closed_cutoff = reference_now - timedelta(days=closed_window_days)

        eligible_vec: list[_RankedCandidate] = []
        for row in vec_rows:
            num = int(row["issue_number"])
            issue = issues_by_num.get(num)
            if issue is not None and self._is_eligible(issue, closed_cutoff):
                eligible_vec.append(_RankedCandidate(issue_number=num, metric=float(row["distance"])))

        eligible_fts: list[_RankedCandidate] = []
        for row in fts_rows:
            num = int(row["issue_number"])
            issue = issues_by_num.get(num)
            if issue is not None and self._is_eligible(issue, closed_cutoff):
                eligible_fts.append(_RankedCandidate(issue_number=num, metric=float(row["rank"])))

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
            issue = issues_by_num[num]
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
        return hits[:top_k]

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
