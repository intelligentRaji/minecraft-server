"""Tests for hybrid sqlite-vec + FTS5 BM25 GitHub issue indexing and duplicate retrieval."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues.index import (
    HybridIssueIndex,
    IndexedIssue,
    build_fts_query,
    summarize_body,
)

from .conftest import DeterministicConceptEmbedder


def _sample_issues(now: datetime) -> list[IndexedIssue]:
    recent = (now - timedelta(days=2)).isoformat()
    stale = (now - timedelta(days=90)).isoformat()
    return [
        IndexedIssue(
            issue_number=14,
            title="Waystone teleport in Twilight Forest puts player underground",
            body_summary="Using a warp stone drops the player inside stone blocks and causes suffocation.",
            state="open",
            labels=("bug", "player-report"),
            html_url="https://github.com/org/repo/issues/14",
            updated_at=recent,
        ),
        IndexedIssue(
            issue_number=21,
            title="Passive Skill Tree UI keybind does not respond",
            body_summary="Pressing O fails to display skill points screen after relogging.",
            state="open",
            labels=("bug", "mod-conflict"),
            html_url="https://github.com/org/repo/issues/21",
            updated_at=recent,
        ),
        IndexedIssue(
            issue_number=30,
            title="Chunky pregen causes TPS drop in Biomes O Plenty",
            body_summary="Heavy server stutter and tick lag when generating chunks.",
            state="closed",
            state_reason="completed",
            labels=("performance",),
            html_url="https://github.com/org/repo/issues/30",
            updated_at=recent,
        ),
        IndexedIssue(
            issue_number=5,
            title="Old double doors hinge bug",
            body_summary="Double doors failed to open together months ago.",
            state="closed",
            state_reason="completed",
            labels=("bug",),
            html_url="https://github.com/org/repo/issues/5",
            updated_at=stale,
        ),
    ]


async def test_search_on_empty_index_returns_empty(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    assert await index.search("waystone bug") == []


async def test_semantic_vector_search_catches_paraphrased_duplicate_without_word_overlap(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    now = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    index = HybridIssueIndex(initialized_db, concept_embedder)
    embedded_count = await index.upsert_issues(_sample_issues(now))
    assert embedded_count == 4

    # No shared exact words with issue #21 ("Passive Skill Tree UI keybind..."),
    # only semantic concept overlap ("talent" -> skill concept bucket).
    hits = await index.search("talent menu broken", top_k=3, now=now)
    assert hits
    assert hits[0].issue.issue_number == 21
    assert hits[0].vector_distance is not None


async def test_fts5_keyword_search_handles_special_minecraft_syntax_safely(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    now = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=99,
                title="ItemProductionLib recipe lookup error for twilightforest:lich",
                body_summary="Exact mod symbol ItemProductionLib throws exception on server.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/99",
                updated_at=now.isoformat(),
            ),
            *_sample_issues(now),
        ]
    )

    hits = await index.search('/issue "ItemProductionLib" OR NOT (twilightforest:lich)?', top_k=3, now=now)
    assert hits
    assert hits[0].issue.issue_number == 99
    assert hits[0].fts_rank is not None


async def test_content_hash_skips_reembedding_metadata_only_updates(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    now = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    index = HybridIssueIndex(initialized_db, concept_embedder)
    initial = _sample_issues(now)[:1]

    assert await index.upsert_issues(initial) == 1
    assert len(concept_embedder.embed_documents_calls) == 1

    # Change only state + updated_at (same title/body/labels) -> 0 embeddings recomputed.
    closed_copy = IndexedIssue(
        issue_number=initial[0].issue_number,
        title=initial[0].title,
        body_summary=initial[0].body_summary,
        state="closed",
        state_reason="completed",
        labels=initial[0].labels,
        html_url=initial[0].html_url,
        updated_at=(now + timedelta(minutes=5)).isoformat(),
    )
    assert await index.upsert_issues([closed_copy]) == 0
    assert len(concept_embedder.embed_documents_calls) == 1

    hits = await index.search("waystone underground", top_k=1, now=now)
    assert hits[0].issue.state == "closed"
    assert hits[0].issue.state_reason == "completed"

    # Change title -> triggers re-embedding.
    edited = IndexedIssue(
        issue_number=initial[0].issue_number,
        title="Waystone teleport suffocation in Twilight Forest (updated)",
        body_summary=initial[0].body_summary,
        state="open",
        labels=initial[0].labels,
        html_url=initial[0].html_url,
        updated_at=(now + timedelta(minutes=10)).isoformat(),
    )
    assert await index.upsert_issues([edited]) == 1
    assert len(concept_embedder.embed_documents_calls) == 2


async def test_stale_closed_issues_are_excluded_while_recently_closed_remain_searchable(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    now = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues(now))

    # Issue #5 (double doors) was closed 90 days ago -> must be filtered out.
    stale_hits = await index.search("double doors hinge open", top_k=5, closed_window_days=30, now=now)
    assert all(hit.issue.issue_number != 5 for hit in stale_hits)

    # Issue #30 (Chunky TPS) was closed 2 days ago -> must still surface.
    recent_hits = await index.search("chunky tps lag", top_k=3, closed_window_days=30, now=now)
    assert recent_hits[0].issue.issue_number == 30


def test_summarize_body_and_build_fts_query_edge_cases() -> None:
    assert summarize_body(None) == ""
    assert summarize_body("  line1\n\n  line2\tline3  ") == "line1 line2 line3"
    truncated = summarize_body("a" * 50, max_chars=20)
    assert len(truncated) == 20
    assert truncated.endswith("...")

    assert build_fts_query("?! / :") is None
    assert build_fts_query("Waystone: waystone? O") == '"waystone"'
    assert build_fts_query("телепорт twilightforest:lich!") == '"телепорт" OR "twilightforest" OR "lich"'
