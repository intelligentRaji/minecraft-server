"""Direct unit tests for HybridIssueIndex (sqlite-vec + FTS5 BM25 RRF) and indexing helpers."""

from __future__ import annotations

import struct
from datetime import UTC, datetime, timedelta

import pytest

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues import index as index_module
from mc_ai_sidecar.issues.index import (
    HybridIssueIndex,
    IndexedIssue,
    IssueSearchHits,
    build_fts_query,
    compute_content_hash,
    serialize_float32,
    summarize_body,
)
from tests.fakes import DEFAULT_CONCEPT_DIMENSIONS, DeterministicConceptEmbedder, StubEmbedder

FIXED_NOW = datetime(2026, 12, 4, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _freeze_index_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(index_module, "_utc_now", lambda: FIXED_NOW)


def _format_hits(hits: IssueSearchHits) -> str:
    return str(
        [
            (
                h.issue.issue_number,
                h.issue.state,
                round(h.rrf_score, 6),
                None if h.vector_distance is None else round(h.vector_distance, 4),
                None if h.fts_rank is None else round(h.fts_rank, 4),
            )
            for h in hits
        ]
    )


def _make_issue(
    issue_number: int,
    *,
    title: str,
    body_summary: str,
    state: str = "open",
    state_reason: str | None = None,
    labels: tuple[str, ...] = ("bug",),
    updated_at: str | None = None,
) -> IndexedIssue:
    return IndexedIssue(
        issue_number=issue_number,
        title=title,
        body_summary=body_summary,
        state=state,
        state_reason=state_reason,
        labels=labels,
        html_url=f"https://github.com/org/repo/issues/{issue_number}",
        updated_at=updated_at or (FIXED_NOW - timedelta(days=2)).isoformat(),
    )


def _sample_issues() -> list[IndexedIssue]:
    recent = (FIXED_NOW - timedelta(days=2)).isoformat()
    stale = (FIXED_NOW - timedelta(days=90)).isoformat()
    return [
        _make_issue(
            14,
            title="Waystone teleport in Twilight Forest puts player underground",
            body_summary="Using a warp stone drops the player inside stone blocks and causes suffocation.",
            labels=("bug", "player-report"),
            updated_at=recent,
        ),
        _make_issue(
            21,
            title="Passive Skill Tree UI keybind does not respond",
            body_summary="Pressing O fails to display skill points screen after relogging.",
            labels=("bug", "mod-conflict"),
            updated_at=recent,
        ),
        _make_issue(
            30,
            title="Chunky pregen causes TPS drop in Biomes O Plenty",
            body_summary="Heavy server stutter and tick lag when generating chunks.",
            state="closed",
            state_reason="completed",
            labels=("performance",),
            updated_at=recent,
        ),
        _make_issue(
            5,
            title="Old double doors hinge bug",
            body_summary="Double doors failed to open together months ago.",
            state="closed",
            state_reason="completed",
            labels=("bug",),
            updated_at=stale,
        ),
    ]


async def test_search_on_empty_index_returns_empty(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)

    hits = await index.search("waystone bug")

    assert hits == [], f"Expected empty search result on empty index, got {_format_hits(hits)}"
    assert concept_embedder.embed_query_calls == [], "Empty index should return before calling embed_query"


async def test_upsert_issues_empty_batch_returns_zero_without_embedding(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)

    embedded = await index.upsert_issues([])

    assert embedded == 0, f"Expected 0 embedded issues for empty batch, got {embedded}"
    assert concept_embedder.embed_documents_calls == []


async def test_upsert_issues_embeds_new_issues_and_returns_count(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)

    embedded = await index.upsert_issues(_sample_issues())

    assert embedded == 4, f"Expected 4 newly embedded issues, got {embedded}"
    assert initialized_db.count_indexed_issues() == 4
    assert len(concept_embedder.embed_documents_calls) == 1


async def test_semantic_vector_search_catches_paraphrased_duplicate_without_word_overlap(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues())
    query = "talent menu broken"

    hits = await index.search(query, top_k=3)

    assert hits, f"Expected semantic hits for {query!r}, got []"
    assert hits[0].issue.issue_number == 21, f"Expected #21 top hit for {query!r}, got {_format_hits(hits)}"
    assert hits[0].vector_distance is not None, f"Expected vector match on #21, got {_format_hits(hits)}"


async def test_unmatched_query_does_not_alias_crash_concept(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            _make_issue(10, title="Client crash on disconnect", body_summary="Timeout error exception on join"),
            _make_issue(11, title="Unrelated nether portal lighting", body_summary="Dark blocks near obsidian frame"),
        ]
    )

    hits = await index.search("nether portal obsidian", top_k=2)

    assert hits, "Expected hits for unmatched query"
    assert hits[0].issue.issue_number == 11, f"Unmatched query should not alias crash issue #10: {_format_hits(hits)}"


async def test_fts5_keyword_search_handles_special_minecraft_syntax_safely(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            _make_issue(
                99,
                title="ItemProductionLib recipe lookup error for twilightforest:lich",
                body_summary="Exact mod symbol ItemProductionLib throws exception on server.",
                updated_at=FIXED_NOW.isoformat(),
            ),
            *_sample_issues(),
        ]
    )
    query = '/issue "ItemProductionLib" OR NOT (twilightforest:lich)?'

    hits = await index.search(query, top_k=3)

    assert hits, f"Expected FTS5 hits for {query!r}, got []"
    assert hits[0].issue.issue_number == 99, f"Expected #99 top hit for {query!r}, got {_format_hits(hits)}"
    assert hits[0].fts_rank is not None, f"Expected FTS5 BM25 rank on #99, got {_format_hits(hits)}"


async def test_search_falls_back_to_vector_only_for_punctuation_query(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues()[:1])

    hits = await index.search("?! / :", top_k=3)

    assert hits, "Expected vector-only fallback hits when FTS5 query tokenizes to None"
    assert hits[0].fts_rank is None, f"Expected fts_rank=None for punctuation-only query, got {_format_hits(hits)}"
    assert hits[0].vector_distance is not None


async def test_upsert_issues_skips_reembedding_for_metadata_only_update(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    initial = _sample_issues()[0]
    await index.upsert_issues([initial])
    closed_copy = _make_issue(
        initial.issue_number,
        title=initial.title,
        body_summary=initial.body_summary,
        state="closed",
        state_reason="completed",
        labels=initial.labels,
        updated_at=(FIXED_NOW + timedelta(minutes=5)).isoformat(),
    )

    reembedded = await index.upsert_issues([closed_copy])

    assert reembedded == 0, f"Metadata-only update should not re-embed, got {reembedded}"
    assert len(concept_embedder.embed_documents_calls) == 1
    hits = await index.search("waystone underground", top_k=1)
    assert hits, "Expected updated issue #14 in search results"
    assert hits[0].issue.state == "closed", f"Expected persisted state='closed', got {hits[0].issue}"
    assert hits[0].issue.state_reason == "completed", f"Expected state_reason='completed', got {hits[0].issue}"


@pytest.mark.parametrize(
    ("updated_title", "updated_body", "updated_labels", "new_query"),
    [
        pytest.param("Chunky TPS spike in Overworld", "Original body.", ("bug",), "chunky tps", id="title-changed"),
        pytest.param(
            "Original title",
            "Passive skill points vanish on relog.",
            ("bug",),
            "skill points",
            id="body-changed",
        ),
        pytest.param("Original title", "Original body.", ("bug", "performance"), "performance", id="labels-changed"),
    ],
)
async def test_upsert_issues_reembeds_and_replaces_index_when_searchable_content_changes(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    updated_title: str,
    updated_body: str,
    updated_labels: tuple[str, ...],
    new_query: str,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues([_make_issue(14, title="Original title", body_summary="Original body.", labels=("bug",))])
    edited = _make_issue(14, title=updated_title, body_summary=updated_body, labels=updated_labels)

    reembedded = await index.upsert_issues([edited])

    assert reembedded == 1, f"Expected searchable edit to re-embed 1 issue, got {reembedded}"
    assert initialized_db.count_indexed_issues() == 1, "Upsert must replace issue #14 in-place without duplicating rows"
    hits = await index.search(new_query, top_k=1)
    assert hits, f"Expected edited issue #14 to match new query {new_query!r}"
    assert hits[0].issue.issue_number == 14, f"Expected #14 for {new_query!r}, got {_format_hits(hits)}"


async def test_search_excludes_closed_issues_older_than_window(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues())

    hits = await index.search("double doors hinge open", top_k=5, closed_window_days=30)

    found_ids = [hit.issue.issue_number for hit in hits]
    assert 5 not in found_ids, f"Stale closed issue #5 leaked into results: {_format_hits(hits)}"


async def test_search_includes_closed_issues_within_window(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues())

    hits = await index.search("chunky tps lag", top_k=3, closed_window_days=30)

    assert hits, "Expected recently closed issue #30 to be returned"
    assert hits[0].issue.issue_number == 30, f"Expected #30 top hit, got {_format_hits(hits)}"


async def test_delete_issue_removes_row_from_metadata_vector_and_fts_tables(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues()[:2])

    deleted = index.delete_issue(14)

    assert deleted is True
    assert index.delete_issue(14) is False, "Deleting an already-removed issue should return False"
    assert initialized_db.count_indexed_issues() == 1
    hits = await index.search("waystone underground twilight forest", top_k=5)
    assert all(hit.issue.issue_number != 14 for hit in hits), (
        f"Deleted issue #14 should not appear in search results, got {_format_hits(hits)}"
    )


@pytest.mark.parametrize(
    ("updated_at", "expected_included"),
    [
        pytest.param("2026-11-04T00:00:00Z", True, id="exact-30d-cutoff-z-suffix"),
        pytest.param("2026-11-04T00:00:00", True, id="exact-30d-cutoff-naive-utc"),
        pytest.param("2026-11-03T23:59:59Z", False, id="one-second-past-cutoff"),
        pytest.param("not-a-timestamp", False, id="malformed-timestamp"),
    ],
)
async def test_search_closed_issue_timestamp_eligibility_boundaries(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    updated_at: str,
    expected_included: bool,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            _make_issue(
                77,
                title="Waystone warp bug",
                body_summary="Teleport bug in Twilight Forest.",
                state="closed",
                updated_at=updated_at,
            )
        ]
    )

    hits = await index.search("waystone warp", top_k=3, closed_window_days=30)
    found_ids = [h.issue.issue_number for h in hits]

    assert (77 in found_ids) is expected_included, (
        f"updated_at={updated_at!r}: expected included={expected_included}, got {_format_hits(hits)}"
    )


async def test_search_ranks_open_issue_above_identically_matching_closed_issue(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    # Give closed issue a lower issue_number so only OPEN_STATE_TIEBREAK_BONUS puts open #20 first.
    await index.upsert_issues(
        [
            _make_issue(10, title="Waystone suffocation bug", body_summary="Player suffocates on warp", state="closed"),
            _make_issue(20, title="Waystone suffocation bug", body_summary="Player suffocates on warp", state="open"),
        ]
    )

    hits = await index.search("waystone suffocation", top_k=2)

    assert len(hits) == 2, f"Expected both issues returned, got {_format_hits(hits)}"
    assert hits[0].issue.issue_number == 20, f"Expected open #20 ranked above closed #10: {_format_hits(hits)}"
    assert hits[0].rrf_score > hits[1].rrf_score, f"Expected open tiebreak score bonus: {_format_hits(hits)}"


@pytest.mark.parametrize(
    ("query", "top_k"),
    [
        pytest.param("waystone", 0, id="top-k-zero"),
        pytest.param("waystone", -1, id="top-k-negative"),
        pytest.param("", 5, id="empty-query"),
        pytest.param("   \t\n  ", 5, id="whitespace-query"),
    ],
)
async def test_search_guards_return_empty_without_calling_embedder(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
    query: str,
    top_k: int,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(_sample_issues()[:1])

    hits = await index.search(query, top_k=top_k)

    assert hits == [], f"Expected [] for query={query!r}, top_k={top_k}, got {_format_hits(hits)}"
    assert concept_embedder.embed_query_calls == [], "Guard should short-circuit before calling embed_query"


async def test_upsert_issues_rejects_mismatched_embedding_dimensions_without_mutating_db(
    initialized_db: SidecarDatabase,
) -> None:
    bad_embedder = StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS, actual_vector_length=3)
    index = HybridIssueIndex(initialized_db, bad_embedder)

    with pytest.raises(ValueError, match="Expected embedding length"):
        await index.upsert_issues(_sample_issues()[:1])

    assert initialized_db.count_indexed_issues() == 0, "Failed dimension check must not persist partial issue rows"


async def test_search_rejects_mismatched_query_embedding_dimension(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    seed_index = HybridIssueIndex(initialized_db, concept_embedder)
    await seed_index.upsert_issues(_sample_issues()[:1])
    bad_search_index = HybridIssueIndex(
        initialized_db,
        StubEmbedder(dimensions=DEFAULT_CONCEPT_DIMENSIONS, actual_vector_length=3),
    )

    with pytest.raises(ValueError, match="Expected query embedding length"):
        await bad_search_index.search("waystone")


def test_compute_content_hash_is_invariant_to_label_order() -> None:
    hash_a = compute_content_hash("Title", "Body", ("bug", "mod-conflict"))
    hash_b = compute_content_hash("Title", "Body", ("mod-conflict", "bug"))

    assert hash_a == hash_b, f"Label order should not change content hash: {hash_a} != {hash_b}"


def test_serialize_float32_packs_little_endian_floats() -> None:
    packed = serialize_float32([1.5, -2.25, 0.0])

    assert packed == struct.pack("<3f", 1.5, -2.25, 0.0), f"Unexpected float32 byte packing: {packed!r}"


@pytest.mark.parametrize(
    ("raw_body", "max_chars", "expected"),
    [
        pytest.param(None, 100, "", id="none-body"),
        pytest.param("  line1\n\n  line2\tline3  ", 100, "line1 line2 line3", id="normalizes-whitespace"),
        pytest.param("a" * 50, 20, "a" * 17 + "...", id="truncates-with-ellipsis"),
    ],
)
def test_summarize_body(raw_body: str | None, max_chars: int, expected: str) -> None:
    actual = summarize_body(raw_body, max_chars=max_chars)

    assert actual == expected, (
        f"summarize_body({raw_body!r}, max_chars={max_chars}) -> {actual!r}, expected {expected!r}"
    )


@pytest.mark.parametrize(
    ("raw_query", "expected"),
    [
        pytest.param("?! / :", None, id="punctuation-only"),
        pytest.param("Waystone: waystone? O", '"waystone"', id="dedupes-and-drops-single-char"),
        pytest.param(
            "телепорт twilightforest:lich!",
            '"телепорт" OR "twilightforest" OR "lich"',
            id="unicode-and-colon-tokens",
        ),
    ],
)
def test_build_fts_query(raw_query: str, expected: str | None) -> None:
    actual = build_fts_query(raw_query)

    assert actual == expected, f"build_fts_query({raw_query!r}) -> {actual!r}, expected {expected!r}"
