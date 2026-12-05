"""Direct unit tests for FastEmbedProvider lazy loading, thread offloading, and normalization."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

import pytest

from mc_ai_sidecar import embeddings as embeddings_module
from mc_ai_sidecar.embeddings import FastEmbedProvider


@dataclass(frozen=True)
class _LoadCall:
    model_name: str
    cache_dir: str | None


class _FakeTextEmbedding:
    """Offline stand-in for fastembed.TextEmbedding recording loads, threads, and batches."""

    def __init__(self) -> None:
        self.load_calls: list[_LoadCall] = []
        self.embed_thread_ids: list[int] = []
        self.embed_batches: list[list[str]] = []

    def __call__(self, *, model_name: str, cache_dir: str | None = None) -> _FakeTextEmbedding:
        self.load_calls.append(_LoadCall(model_name=model_name, cache_dir=cache_dir))
        return self

    def embed(self, documents: list[str]) -> Iterable[list[float]]:
        self.embed_thread_ids.append(threading.get_ident())
        self.embed_batches.append(list(documents))

        def _vectors() -> Iterator[list[float]]:
            for doc in documents:
                yield [float(len(doc)), 1.0]

        return _vectors()


@pytest.fixture
def fake_fastembed(monkeypatch: pytest.MonkeyPatch) -> _FakeTextEmbedding:
    fake = _FakeTextEmbedding()
    monkeypatch.setattr(embeddings_module, "TextEmbedding", fake)
    return fake


def test_fastembed_provider_exposes_configured_dimensions() -> None:
    provider = FastEmbedProvider(model_name="test-model", dimensions=384, cache_dir=None)

    assert provider.dimensions == 384, f"Expected dimensions=384, got {provider.dimensions}"


async def test_fastembed_provider_empty_batch_short_circuits_without_loading_model(
    fake_fastembed: _FakeTextEmbedding,
) -> None:
    provider = FastEmbedProvider(model_name="test-model", dimensions=2, cache_dir=None)

    result = await provider.embed_documents([])

    assert result == [], f"Expected empty batch result [], got {result}"
    assert fake_fastembed.load_calls == [], f"Model should not load on empty batch, got {fake_fastembed.load_calls}"


@pytest.mark.parametrize("cache_dir", [None, "/app/cache"])
async def test_fastembed_provider_forwards_model_and_cache_dir(
    fake_fastembed: _FakeTextEmbedding,
    cache_dir: str | None,
) -> None:
    provider = FastEmbedProvider(model_name="multi-mini", dimensions=2, cache_dir=cache_dir)

    vector = await provider.embed_query("hello")

    assert vector == [5.0, 1.0], f"Expected vector [5.0, 1.0], got {vector}"
    assert fake_fastembed.load_calls == [_LoadCall(model_name="multi-mini", cache_dir=cache_dir)], (
        f"Unexpected model load calls: {fake_fastembed.load_calls}"
    )


async def test_fastembed_provider_offloads_inference_to_worker_thread(
    fake_fastembed: _FakeTextEmbedding,
) -> None:
    provider = FastEmbedProvider(model_name="test-model", dimensions=2, cache_dir=None)
    event_loop_thread = threading.get_ident()

    await provider.embed_query("waystone")

    assert len(fake_fastembed.embed_thread_ids) == 1, (
        f"Expected 1 embed call, got {len(fake_fastembed.embed_thread_ids)}"
    )
    assert fake_fastembed.embed_thread_ids[0] != event_loop_thread, (
        f"Expected embed off event-loop thread ({event_loop_thread}), ran on {fake_fastembed.embed_thread_ids[0]}"
    )


async def test_fastembed_provider_initializes_model_once_under_concurrent_calls(
    fake_fastembed: _FakeTextEmbedding,
) -> None:
    provider = FastEmbedProvider(model_name="test-model", dimensions=2, cache_dir=None)

    results = await asyncio.gather(
        provider.embed_query("one"),
        provider.embed_documents(["two", "three"]),
    )

    assert len(fake_fastembed.load_calls) == 1, f"Expected single lazy model load, got {fake_fastembed.load_calls}"
    assert results == [[3.0, 1.0], [[3.0, 1.0], [5.0, 1.0]]], f"Unexpected concurrent embed results: {results}"
    assert len(fake_fastembed.embed_batches) == 2
