"""Shared pytest fixtures and deterministic embedding fakes for mc-ai-sidecar tests."""

from __future__ import annotations

import math
from collections.abc import Generator, Sequence
from pathlib import Path

import pytest

from mc_ai_sidecar.db import SidecarDatabase
from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingVector

CONCEPT_SYNONYMS: tuple[tuple[str, ...], ...] = (
    ("waystone", "teleport", "warp", "void", "underground", "suffocate"),
    ("skill", "talent", "passive", "points", "keybind", "press"),
    ("twilight", "lich", "naga", "forest", "tower", "boss"),
    ("lag", "tps", "chunk", "chunky", "freeze", "stutter"),
    ("door", "doors", "double", "open", "hinge"),
    ("recipe", "craft", "cutting", "board", "cooking", "delight"),
    ("clan", "suffix", "prefix", "chat", "luckperms", "permission"),
    ("crash", "disconnect", "kick", "error", "exception", "timeout"),
)


class DeterministicConceptEmbedder:
    """Offline deterministic EmbeddingProvider mapping Minecraft domain concepts to unit vectors."""

    def __init__(self, *, dimensions: int = len(CONCEPT_SYNONYMS)) -> None:
        self._dimensions = dimensions
        self.embed_query_calls: list[str] = []
        self.embed_documents_calls: list[list[str]] = []

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _vectorize(self, text: str) -> EmbeddingVector:
        lowered = text.lower()
        vec: EmbeddingVector = [0.0] * self._dimensions
        for idx, keywords in enumerate(CONCEPT_SYNONYMS[: self._dimensions]):
            hits = sum(1.0 for kw in keywords if kw in lowered)
            vec[idx] = hits
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            vec[-1] = 1.0
            return vec
        return [v / norm for v in vec]

    async def embed_query(self, text: str) -> EmbeddingVector:
        self.embed_query_calls.append(text)
        return self._vectorize(text)

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        batch = list(texts)
        self.embed_documents_calls.append(batch)
        return [self._vectorize(text) for text in batch]


@pytest.fixture
def concept_embedder() -> DeterministicConceptEmbedder:
    return DeterministicConceptEmbedder()


@pytest.fixture
def initialized_db(tmp_path: Path, concept_embedder: DeterministicConceptEmbedder) -> Generator[SidecarDatabase]:
    db = SidecarDatabase(tmp_path / "sidecar.db", embedding_dimensions=concept_embedder.dimensions)
    db.initialize()
    yield db
    db.close()
