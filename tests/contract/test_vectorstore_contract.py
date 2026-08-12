"""Единый контракт порта `VectorStore` — прогоняется по всем адаптерам.

`memory` идёт всегда (чистый Python), `pgvector` и `qdrant` — когда доступны сервисы.
Тесты сформулированы через наблюдаемое поведение, а не через реализацию: SQL, Qdrant-API
и Python-предикат обязаны отвечать одинаково.
"""

from __future__ import annotations

import pytest

from app.config import get_settings
from app.domain.ports import VectorStore
from app.domain.rag import Chunk

pytestmark = pytest.mark.integration

_DIM = get_settings().embed_dimension


def _vec(*hot: int) -> list[float]:
    """Разреженный вектор нужной размерности: единицы в указанных позициях."""
    v = [0.0] * _DIM
    for i in hot:
        v[i] = 1.0
    return v


def _chunk(cid: str, source: str, content: str, vuln_class: str | None) -> Chunk:
    meta = {} if vuln_class is None else {"class": vuln_class}
    return Chunk(id=cid, source=source, content=content, metadata=meta)


def _seed(store: VectorStore) -> None:
    chunks = [
        _chunk("c1", "contract/a.md", "reentrancy external call before state write", "reentrancy"),
        _chunk("c2", "contract/a.md", "oracle spot price manipulation via flash loan", "oracle"),
        _chunk("c3", "contract/b.md", "general notes about auditing smart contracts", None),
    ]
    store.replace_source("contract/a.md", chunks[:2], [_vec(0), _vec(1)])
    store.replace_source("contract/b.md", chunks[2:], [_vec(2)])


def test_dense_search_returns_nearest_first(store: VectorStore) -> None:
    _seed(store)
    results = store.search(_vec(0), top_k=3)
    assert results, "dense-поиск не вернул ничего"
    assert results[0].chunk.id == "c1"


def test_class_filter_keeps_class_and_general(store: VectorStore) -> None:
    """Семантика та же, что в SQL: `COALESCE(class,'general') IN (класс,'general')`."""
    _seed(store)
    ids = {r.chunk.id for r in store.search(_vec(0), top_k=10, vuln_class="reentrancy")}
    assert "c1" in ids  # свой класс
    assert "c3" in ids  # чанк без класса читается как general
    assert "c2" not in ids  # чужой класс отсечён


def test_no_class_filter_returns_everything(store: VectorStore) -> None:
    _seed(store)
    ids = {r.chunk.id for r in store.search(_vec(0), top_k=10)}
    assert ids == {"c1", "c2", "c3"}


def test_add_is_idempotent_by_chunk_id(store: VectorStore) -> None:
    _seed(store)
    before = len(store.search(_vec(0), top_k=10))
    store.add([_chunk("c1", "contract/a.md", "updated content", "reentrancy")], [_vec(0)])
    after = store.search(_vec(0), top_k=10)
    assert len(after) == before, "повторный add по тому же id создал дубль"
    assert any(r.chunk.content == "updated content" for r in after)


def test_replace_source_removes_orphans(store: VectorStore) -> None:
    _seed(store)
    # Документ «сжался» до одного чанка — второй обязан исчезнуть.
    store.replace_source(
        "contract/a.md", [_chunk("c1", "contract/a.md", "only one left", "reentrancy")], [_vec(0)]
    )
    ids = {r.chunk.id for r in store.search(_vec(0), top_k=10)}
    assert "c1" in ids
    assert "c2" not in ids, "orphan-чанк пережил replace_source"


def test_search_text_is_ranked_or_empty(store: VectorStore) -> None:
    """Контракт порта: либо упорядочено по релевантности, либо пусто.

    Пустой ответ — легальная реализация (Qdrant так и делает, потому что `scroll` не
    ранжирует). Чего быть не должно — произвольного порядка: его вес в RRF задаётся
    позицией, то есть шум стал бы неотличим от сигнала.
    """
    _seed(store)
    results = store.search_text("reentrancy external call", top_k=10)
    if not results:
        return
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True), f"порядок не по убыванию: {scores}"


def test_search_text_survives_meaningless_query(store: VectorStore) -> None:
    """Запрос без значимых лексем не должен ронять бэкенд (to_tsquery('') — syntax error)."""
    _seed(store)
    assert store.search_text("!!! ??? ...", top_k=5) == []


def test_search_text_does_not_crash_on_tsquery_metacharacters(store: VectorStore) -> None:
    """Текст приходит из тела POST /audit — операторы tsquery в нём не гипотеза."""
    _seed(store)
    store.search_text("owner's & (call | drop) !x <-> 'quoted'", top_k=5)


def test_repeated_search_is_deterministic(store: VectorStore) -> None:
    """Метрики качества считаются поверх этого порядка — он обязан быть стабильным."""
    _seed(store)
    first = [r.chunk.id for r in store.search(_vec(0), top_k=10)]
    second = [r.chunk.id for r in store.search(_vec(0), top_k=10)]
    assert first == second
