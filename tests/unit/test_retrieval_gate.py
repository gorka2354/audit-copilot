"""Офлайновый гейт качества retrieval: метрики не должны падать ниже базлайна.

Работает вхолодную — записанные эмбеддинги (`ReplayEmbedder`) + хранилище в памяти,
поэтому проходит на чистой машине без Ollama, Postgres и ключей, и может стоять в CI.

## Что гейтится и почему именно это

Гейтится `dense`: косинус здесь — та же математика, что в проде, поэтому число
сопоставимо. `hybrid` гейтится тоже, но как МЕХАНИКА фьюжна, а не как предсказание
прода: офлайновый sparse считается через `overlap_score`, а не `ts_rank_cd`. Живой
sparse проверяется интеграционным тестом на настоящем Postgres.

Сравнение — «не хуже базлайна», а не точное равенство. Урок из `test_recall_gate.py`,
где точные равенства красят сборку при УЛУЧШЕНИИ метрики. Прогон детерминирован
(фиксированные векторы + чистые функции + тайбрейк по `chunk.id`), поэтому допуск
крошечный: любая реальная просадка его пробивает.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.adapters.embedder.replay_embed import ReplayEmbedder
from app.adapters.vectorstore.memory_store import InMemoryVectorStore
from app.domain.rag import RetrievedChunk
from app.eval.retrieval_gold import GOLD_HUMAN
from app.eval.retrieval_harness import build_index, score_gold
from app.rag.classify import KeywordClassifier

_BASELINE = Path(__file__).resolve().parents[2] / "assets" / "eval" / "baseline-retrieval.json"

# Прогон детерминирован, поэтому допуск нужен только против дрейфа float.
_EPS = 1e-6

SCHEMES = ("none", "task")
GATED_VARIANTS = ("dense", "hybrid")


def _baseline() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_BASELINE.read_text(encoding="utf-8"))
    schemes: dict[str, Any] = data["schemes"]
    return schemes


def _embedder(scheme: str) -> ReplayEmbedder:
    return ReplayEmbedder(ReplayEmbedder.fixture_path(scheme), expect_scheme=scheme)


@pytest.mark.parametrize("scheme", SCHEMES)
@pytest.mark.parametrize("variant", GATED_VARIANTS)
@pytest.mark.parametrize("subset", ["overall", "human", "assisted"])
def test_retrieval_not_worse_than_baseline(scheme: str, variant: str, subset: str) -> None:
    from app.eval.retrieval_gold import GOLD_ASSISTED

    expected = _baseline()[scheme][variant][subset]
    embedder = _embedder(scheme)
    classifier = KeywordClassifier()
    store = build_index(embedder, classifier)
    gold = {
        "overall": GOLD_HUMAN + GOLD_ASSISTED,
        "human": GOLD_HUMAN,
        "assisted": GOLD_ASSISTED,
    }[subset]

    scores = score_gold(gold, embedder, store, variant, classifier)

    assert scores.n == expected["n"]
    for name, actual, floor in (
        ("ndcg@5", scores.ndcg, expected["ndcg@5"]),
        ("mrr", scores.mrr, expected["mrr"]),
        ("recall@5", scores.recall, expected["recall@5"]),
    ):
        assert actual >= floor - _EPS, (
            f"{scheme}/{variant}/{subset}: {name} упал {floor:.4f} → {actual:.4f}. "
            "Если это осознанное изменение — обнови базлайн: "
            "uv run python scripts/eval_retrieval.py --write-baseline"
        )


def test_run_is_deterministic() -> None:
    """Два прогона дают побайтово те же числа — иначе гейт нечем сравнивать."""
    classifier = KeywordClassifier()
    runs = []
    for _ in range(2):
        embedder = _embedder("task")
        store = build_index(embedder, classifier)
        runs.append(score_gold(GOLD_HUMAN, embedder, store, "hybrid", classifier))
    assert runs[0] == runs[1]


def test_gate_catches_degraded_ranking(monkeypatch: pytest.MonkeyPatch) -> None:
    """Мета-тест: гейт обязан ловить порчу ранжирования.

    Мутация выбрана ПРОВЕРЕННО разрушительной — переворот выдачи. Напрашивающаяся
    мутация «сломать константу RRF (k=60 → 0)» здесь не годится: на индексе из ~10
    чанков она метрики УЛУЧШАЕТ (при k=60 все вклады лежат в 1/61…1/70 и RRF почти
    усредняет ветви, а при k=0 сильный список доминирует). Гейт, поставленный на неё,
    остался бы зелёным — то есть «зуб» был бы декоративным.
    """
    embedder = _embedder("task")
    classifier = KeywordClassifier()
    store = build_index(embedder, classifier)
    healthy = score_gold(GOLD_HUMAN, embedder, store, "dense", classifier)

    original = InMemoryVectorStore.search

    def reversed_search(
        self: InMemoryVectorStore, *args: Any, **kwargs: Any
    ) -> list[RetrievedChunk]:
        return list(reversed(original(self, *args, **kwargs)))

    monkeypatch.setattr(InMemoryVectorStore, "search", reversed_search)
    broken = score_gold(GOLD_HUMAN, embedder, store, "dense", classifier)

    assert broken.ndcg < healthy.ndcg - _EPS
    assert broken.ndcg < _baseline()["task"]["dense"]["human"]["ndcg@5"] - _EPS


def test_baseline_covers_every_gated_combination() -> None:
    """Базлайн не должен молча потерять конфигурацию — иначе гейт её перестанет проверять."""
    baseline = _baseline()
    assert set(baseline) == set(SCHEMES)
    for scheme in SCHEMES:
        assert set(baseline[scheme]) == set(GATED_VARIANTS)
        for variant in GATED_VARIANTS:
            assert set(baseline[scheme][variant]) == {"overall", "human", "assisted"}
