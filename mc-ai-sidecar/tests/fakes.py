"""Deterministic offline test doubles for mc-ai-sidecar embedding providers."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingVector

WORD_PATTERN = re.compile(r"\w+")

CONCEPT_SYNONYMS: tuple[tuple[str, ...], ...] = (
    ("waystone", "waystones", "teleport", "warp", "void", "underground", "suffocate", "suffocation"),
    ("skill", "skills", "talent", "talents", "passive", "points", "keybind", "press", "pressing"),
    ("twilight", "twilightforest", "lich", "naga", "forest", "tower", "boss"),
    ("lag", "tps", "chunk", "chunks", "chunky", "freeze", "stutter"),
    ("door", "doors", "double", "open", "hinge"),
    ("recipe", "recipes", "craft", "cutting", "board", "cooking", "delight"),
    ("clan", "clans", "suffix", "prefix", "chat", "luckperms", "permission"),
    ("crash", "disconnect", "kick", "error", "exception", "timeout"),
)
# Reserve one extra trailing dimension solely for unmatched text so it never aliases any concept bucket.
DEFAULT_CONCEPT_DIMENSIONS = len(CONCEPT_SYNONYMS) + 1


class DeterministicConceptEmbedder:
    """Offline EmbeddingProvider mapping whole-word Minecraft concepts to disjoint unit vectors."""

    def __init__(self, *, dimensions: int = DEFAULT_CONCEPT_DIMENSIONS) -> None:
        if dimensions < len(CONCEPT_SYNONYMS) + 1:
            raise ValueError(f"dimensions must be >= {len(CONCEPT_SYNONYMS) + 1}, got {dimensions}.")
        self._dimensions = dimensions
        self.embed_query_calls: list[str] = []
        self.embed_documents_calls: list[list[str]] = []

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _vectorize(self, text: str) -> EmbeddingVector:
        tokens = set(WORD_PATTERN.findall(text.lower()))
        vec: EmbeddingVector = [0.0] * self._dimensions
        for idx, keywords in enumerate(CONCEPT_SYNONYMS):
            vec[idx] = float(sum(1 for kw in keywords if kw in tokens))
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


class StubEmbedder:
    """Minimal EmbeddingProvider returning constant vectors for app wiring and error-path tests."""

    def __init__(self, *, dimensions: int, actual_vector_length: int | None = None) -> None:
        self._dimensions = dimensions
        self._actual_vector_length = actual_vector_length if actual_vector_length is not None else dimensions
        self.embed_query_calls: list[str] = []
        self.embed_documents_calls: list[list[str]] = []

    @property
    def dimensions(self) -> int:
        return self._dimensions

    async def embed_query(self, text: str) -> EmbeddingVector:
        self.embed_query_calls.append(text)
        return [1.0] + [0.0] * max(self._actual_vector_length - 1, 0)

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        batch = list(texts)
        self.embed_documents_calls.append(batch)
        return [[1.0] + [0.0] * max(self._actual_vector_length - 1, 0) for _ in batch]
