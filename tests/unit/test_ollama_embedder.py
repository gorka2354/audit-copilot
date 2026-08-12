"""Юнит-тесты Ollama-эмбеддера с мок-транспортом httpx (без сети)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from app.adapters.embedder.ollama_embed import EmbedderError, OllamaEmbedder
from app.domain.rag import EmbedTask


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_returns_vectors_in_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2], [0.3, 0.4]]})

    emb = OllamaEmbedder("m", client=_client(handler), dimension=2)
    assert emb.embed(["a", "b"]) == [[0.1, 0.2], [0.3, 0.4]]


def test_empty_input_skips_network() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"embeddings": []})

    emb = OllamaEmbedder("m", client=_client(handler))
    assert emb.embed([]) == []
    assert not calls  # пустой вход не дёргает сеть


def test_count_mismatch_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1]]})  # 1 вектор на 2 текста

    emb = OllamaEmbedder("m", client=_client(handler))
    with pytest.raises(EmbedderError):
        emb.embed(["a", "b"])


def test_http_error_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    emb = OllamaEmbedder("m", client=_client(handler))
    with pytest.raises(EmbedderError):
        emb.embed(["a"])


def test_dimension_mismatch_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2, 0.3]]})  # 3-мерный

    emb = OllamaEmbedder("m", client=_client(handler), dimension=2)  # ждём 2
    with pytest.raises(EmbedderError, match="размерность"):
        emb.embed(["a"])


def _capture_input() -> tuple[list[list[str]], Callable[[httpx.Request], httpx.Response]]:
    """Хендлер, записывающий фактический `input`, ушедший в Ollama."""
    seen: list[list[str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        seen.append(payload["input"])
        return httpx.Response(200, json={"embeddings": [[0.1, 0.2] for _ in payload["input"]]})

    return seen, handler


def test_task_prefix_applied_per_task() -> None:
    """nomic-embed-text обучен с инструкционными префиксами; Ollama их не добавляет."""
    seen, handler = _capture_input()
    emb = OllamaEmbedder("m", client=_client(handler), dimension=2)

    emb.embed(["chunk text"])  # дефолт — документ
    emb.embed(["a query"], task=EmbedTask.QUERY)
    emb.embed(["some code"], task=EmbedTask.CLASSIFICATION)

    assert seen == [
        ["search_document: chunk text"],
        ["search_query: a query"],
        ["classification: some code"],
    ]


def test_prefix_applied_to_every_item_of_batch() -> None:
    seen, handler = _capture_input()
    emb = OllamaEmbedder("m", client=_client(handler), dimension=2)

    emb.embed(["one", "two", "three"], task=EmbedTask.QUERY)

    assert seen == [["search_query: one", "search_query: two", "search_query: three"]]


def test_batch_of_queries_is_one_request() -> None:
    """Регрессия: батч запросов агента обязан оставаться ОДНИМ сетевым вызовом.

    Коммит 85ee74b свёл эмбеддинги запросов по всем находкам контракта в один вызов;
    поштучная сигнатура вернула бы N запросов при _MAX_FINDINGS = 50.
    """
    seen, handler = _capture_input()
    emb = OllamaEmbedder("m", client=_client(handler), dimension=2)

    emb.embed([f"finding {i}" for i in range(50)], task=EmbedTask.QUERY)

    assert len(seen) == 1
    assert len(seen[0]) == 50
