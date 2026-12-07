"""Deterministic offline test doubles for mc-ai-sidecar embedding providers."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from mc_ai_sidecar.embeddings import EmbeddingBatch, EmbeddingVector
from mc_ai_sidecar.issues.index import IssueSearchHits
from mc_ai_sidecar.issues.schemas import IssueReportRequest, IssueTriageDecision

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


class FakeClock:
    """Monotonic virtual clock for deterministic TTL and sliding-window tests."""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError(f"Monotonic clock cannot move backwards by {seconds}s.")
        self.now += seconds


class StubTriager:
    """Deterministic offline IssueTriager returning a fixed decision or raising a configured error."""

    def __init__(self, decision: IssueTriageDecision | None = None, *, error: Exception | None = None) -> None:
        self._decision = decision
        self._error = error
        self.calls: list[tuple[IssueReportRequest, IssueSearchHits]] = []

    async def triage(self, request: IssueReportRequest, candidates: IssueSearchHits) -> IssueTriageDecision:
        self.calls.append((request, candidates))
        if self._error is not None:
            raise self._error
        assert self._decision is not None
        return self._decision


class StubGitHubTokenProvider:
    """Deterministic GitHubTokenProvider double for unit tests."""

    def __init__(self, *tokens: str) -> None:
        self._tokens = list(tokens) if tokens else ["ghs_test_token"]
        self._index = 0
        self.invalidated_tokens: list[str | None] = []
        self.closed = False

    @property
    def is_configured(self) -> bool:
        return bool(self._tokens and self._tokens[0].strip())

    async def get_token(self) -> str:
        if not self.is_configured:
            raise RuntimeError("StubGitHubTokenProvider is unconfigured.")
        idx = min(self._index, len(self._tokens) - 1)
        return self._tokens[idx]

    def invalidate(self, failed_token: str | None = None) -> None:
        self.invalidated_tokens.append(failed_token)
        if self._index + 1 < len(self._tokens):
            self._index += 1

    async def aclose(self) -> None:
        self.closed = True
