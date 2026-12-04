"""Text embedding abstraction backed by FastEmbed (ONNX) offloaded to a worker thread."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from fastembed import TextEmbedding

type EmbeddingVector = list[float]
type EmbeddingBatch = list[EmbeddingVector]


class EmbeddingProvider(Protocol):
    """Async embedding interface shared by issue search and future server docs RAG."""

    @property
    def dimensions(self) -> int: ...

    async def embed_query(self, text: str) -> EmbeddingVector: ...

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch: ...


class FastEmbedProvider:
    """Lazy-loading FastEmbed wrapper offloading ONNX CPU inference via asyncio.to_thread."""

    def __init__(
        self,
        *,
        model_name: str,
        dimensions: int,
        cache_dir: str | None,
    ) -> None:
        self._model_name = model_name
        self._dimensions = dimensions
        self._cache_dir = cache_dir
        self._lock = threading.Lock()
        self._model: TextEmbedding | None = None

    @property
    def dimensions(self) -> int:
        return self._dimensions

    def _get_model(self) -> TextEmbedding:
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                if self._cache_dir:
                    self._model = TextEmbedding(model_name=self._model_name, cache_dir=self._cache_dir)
                else:
                    self._model = TextEmbedding(model_name=self._model_name)
            return self._model

    def _embed_sync(self, texts: Sequence[str]) -> EmbeddingBatch:
        if not texts:
            return []
        model = self._get_model()
        vectors = model.embed(list(texts))
        return [[float(x) for x in vec] for vec in vectors]

    async def embed_query(self, text: str) -> EmbeddingVector:
        vectors = await asyncio.to_thread(self._embed_sync, [text])
        return vectors[0]

    async def embed_documents(self, texts: Sequence[str]) -> EmbeddingBatch:
        return await asyncio.to_thread(self._embed_sync, texts)
