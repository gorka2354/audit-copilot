"""Юнит-тесты `ReplayEmbedder`: отказ вместо тихой подмены — главное его свойство."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.adapters.embedder.replay_embed import ReplayEmbedder, ReplayEmbedderError, vector_key
from app.domain.rag import EmbedTask


def _write_fixture(
    path: Path,
    entries: dict[tuple[str, EmbedTask], list[float]],
    *,
    scheme: str = "task",
    dim: int = 2,
) -> Path:
    payload = {
        "meta": {
            "model": "m",
            "dim": dim,
            "prefix_scheme": scheme,
            "generated_at": "",
            "git_sha": "",
        },
        "vectors": {vector_key(text, task): vec for (text, task), vec in entries.items()},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_returns_recorded_vector(tmp_path: Path) -> None:
    fixture = _write_fixture(tmp_path / "f.json", {("hello", EmbedTask.DOCUMENT): [0.1, 0.2]})
    emb = ReplayEmbedder(fixture)
    assert emb.embed(["hello"]) == [[0.1, 0.2]]


def test_same_text_different_task_are_distinct_vectors(tmp_path: Path) -> None:
    """Ключевой инвариант: ingest эмбеддит один chunk.content как документ И как вход
    классификатора. При ключе по одному тексту второй вектор затёр бы первый молча."""
    text = "identical chunk text"
    fixture = _write_fixture(
        tmp_path / "f.json",
        {
            (text, EmbedTask.DOCUMENT): [1.0, 0.0],
            (text, EmbedTask.CLASSIFICATION): [0.0, 1.0],
        },
    )
    emb = ReplayEmbedder(fixture)
    assert emb.embed([text], task=EmbedTask.DOCUMENT) == [[1.0, 0.0]]
    assert emb.embed([text], task=EmbedTask.CLASSIFICATION) == [[0.0, 1.0]]


def test_unknown_text_raises_instead_of_returning_zeros(tmp_path: Path) -> None:
    fixture = _write_fixture(tmp_path / "f.json", {("known", EmbedTask.DOCUMENT): [0.1, 0.2]})
    emb = ReplayEmbedder(fixture)
    with pytest.raises(ReplayEmbedderError, match="перезапиши фикстуру"):
        emb.embed(["never recorded"])


def test_unknown_task_for_known_text_raises(tmp_path: Path) -> None:
    fixture = _write_fixture(tmp_path / "f.json", {("hello", EmbedTask.DOCUMENT): [0.1, 0.2]})
    emb = ReplayEmbedder(fixture)
    with pytest.raises(ReplayEmbedderError):
        emb.embed(["hello"], task=EmbedTask.QUERY)


def test_scheme_mismatch_refuses_to_serve(tmp_path: Path) -> None:
    """Фикстуры двух схем содержат РАЗНЫЕ векторы — подмена исказила бы дельту."""
    fixture = _write_fixture(
        tmp_path / "f.json", {("hello", EmbedTask.DOCUMENT): [0.1, 0.2]}, scheme="none"
    )
    with pytest.raises(ReplayEmbedderError, match="схемой префиксов"):
        ReplayEmbedder(fixture, expect_scheme="task")


def test_missing_fixture_points_at_the_recorder(tmp_path: Path) -> None:
    with pytest.raises(ReplayEmbedderError, match="record_embeddings"):
        ReplayEmbedder(tmp_path / "absent.json")


def test_empty_input_returns_empty(tmp_path: Path) -> None:
    fixture = _write_fixture(tmp_path / "f.json", {})
    assert ReplayEmbedder(fixture).embed([]) == []


def test_committed_fixtures_cover_the_whole_gate() -> None:
    """Обе закоммиченные фикстуры должны отдавать всё, что просит гейт."""
    from app.eval.retrieval_gold import GOLD
    from app.eval.retrieval_harness import build_index
    from app.rag.classify import KeywordClassifier

    for scheme in ("none", "task"):
        emb = ReplayEmbedder(ReplayEmbedder.fixture_path(scheme), expect_scheme=scheme)
        build_index(emb, KeywordClassifier())  # упадёт, если чанк не записан
        emb.embed([q for q, _ in GOLD], task=EmbedTask.QUERY)  # упадёт, если запрос не записан
