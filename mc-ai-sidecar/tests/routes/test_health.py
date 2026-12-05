"""Direct unit tests for the GET /health handler across DB lifecycle states."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.issues.index import HybridIssueIndex, IndexedIssue
from mc_ai_sidecar.routes.health import HealthResponse, health
from tests.fakes import DeterministicConceptEmbedder


def test_health_handler_reports_uninitialized_db(tmp_path: Path) -> None:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=9)

    response = health(db=db)

    assert response == HealthResponse(status="ok", db_ready=False, indexed_issues=0), (
        f"Expected db_ready=False for uninitialized DB, got {response}"
    )


def test_health_handler_reports_initialized_empty_db(initialized_db: SidecarDatabase) -> None:
    response = health(db=initialized_db)

    assert response == HealthResponse(status="ok", db_ready=True, indexed_issues=0), (
        f"Expected db_ready=True and 0 indexed issues, got {response}"
    )


async def test_health_handler_reports_nonzero_indexed_issue_count(
    initialized_db: SidecarDatabase,
    concept_embedder: DeterministicConceptEmbedder,
) -> None:
    index = HybridIssueIndex(initialized_db, concept_embedder)
    await index.upsert_issues(
        [
            IndexedIssue(
                issue_number=1,
                title="Waystone bug",
                body_summary="Teleport drops into void.",
                state="open",
                labels=("bug",),
                html_url="https://github.com/org/repo/issues/1",
                updated_at=datetime(2026, 12, 4, tzinfo=UTC).isoformat(),
            )
        ]
    )

    response = health(db=initialized_db)

    assert response == HealthResponse(status="ok", db_ready=True, indexed_issues=1), (
        f"Expected indexed_issues=1 after upsert, got {response}"
    )
