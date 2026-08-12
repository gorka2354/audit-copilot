"""Векторное хранилище в памяти за портом `VectorStore` — третий бэкенд, для офлайн-eval.

Существует, чтобы метрики retrieval считались вхолодную: без Postgres, без Qdrant, без
сети. Это делает заявленные числа воспроизводимыми на чистой машине и позволяет гейтить
качество поиска в CI.

Границы честности прописаны явно, потому что тут легко обмануть себя:

- `search` — косинус, ровно та же математика, что у pgvector/Qdrant. Числа сопоставимы.
- `search_text` — доля совпавших токенов запроса (`overlap_score`), а НЕ `ts_rank_cd`
  (cover density по позициям) и не претензия на его повторение. Контракт порта требует
  «упорядочено по релевантности», а не «той же формулой». Поэтому офлайн-гейт НЕ гейтит
  абсолютные hybrid-числа: корректность sparse проверяется живым Postgres в интеграции,
  а здесь измеряется dense-ранжирование, механика RRF и эффект task-префиксов.
- класс-фильтр — та же семантика, что в SQL (`COALESCE(class,'general') IN (класс,'general')`),
  и сверяется contract-сьютой по всем трём адаптерам.

В `app/`, а не в `tests/`, сознательно: его импортируют и `scripts/record_embeddings.py`,
и параметризованная contract-сьюта. В `factory.build_store` не заводится — это
инструмент eval, а не прод-бэкенд.
"""

from __future__ import annotations

from app.domain.lexical import overlap_score, tokenize
from app.domain.rag import Chunk, RetrievedChunk


def matches_class(metadata: dict[str, str], vuln_class: str | None) -> bool:
    """Повторяет SQL-условие класс-фильтра: `None` пропускает всё, иначе класс + general."""
    if vuln_class is None:
        return True
    return metadata.get("class", "general") in (vuln_class, "general")


class InMemoryVectorStore:
    """`VectorStore` поверх словаря — для офлайн-eval и contract-тестов."""

    name = "memory"

    def __init__(self) -> None:
        self._chunks: dict[str, Chunk] = {}
        self._vectors: dict[str, list[float]] = {}

    def add(self, chunks: list[Chunk], embeddings: list[list[float]]) -> None:
        for chunk, embedding in zip(chunks, embeddings, strict=True):
            self._chunks[chunk.id] = chunk
            self._vectors[chunk.id] = embedding

    def replace_source(
        self, source: str, chunks: list[Chunk], embeddings: list[list[float]]
    ) -> None:
        for chunk_id in [cid for cid, c in self._chunks.items() if c.source == source]:
            del self._chunks[chunk_id]
            del self._vectors[chunk_id]
        self.add(chunks, embeddings)

    def search(
        self, query_embedding: list[float], *, top_k: int = 5, vuln_class: str | None = None
    ) -> list[RetrievedChunk]:
        scored = [
            (_cosine(query_embedding, self._vectors[cid]), chunk)
            for cid, chunk in self._chunks.items()
            if matches_class(chunk.metadata, vuln_class)
        ]
        return _rank(scored, top_k)

    def search_text(
        self, query: str, *, top_k: int = 5, vuln_class: str | None = None
    ) -> list[RetrievedChunk]:
        tokens = tokenize(query)
        if not tokens:
            return []
        scored = [
            (overlap_score(tokens, chunk.content), chunk)
            for chunk in self._chunks.values()
            if matches_class(chunk.metadata, vuln_class)
        ]
        # Нулевое перекрытие — это отсутствие совпадения, а не слабое совпадение:
        # SQL-бэкенд такие строки не вернёт вовсе (`@@` их отфильтрует).
        return _rank([(s, c) for s, c in scored if s > 0.0], top_k)

    def close(self) -> None:
        """Ресурсов нет — метод существует ради совместимости с портом."""

    def __len__(self) -> int:
        return len(self._chunks)


def _rank(scored: list[tuple[float, Chunk]], top_k: int) -> list[RetrievedChunk]:
    """Отсортировать по убыванию score с детерминированным тайбрейком по `chunk.id`.

    Тайбрейк не косметика: поверх этого порядка считаются метрики качества, и без него
    равные score упорядочивались бы порядком вставки, то есть метрика кодировала бы
    деталь реализации.
    """
    ordered = sorted(scored, key=lambda pair: (-pair[0], pair[1].id))
    return [RetrievedChunk(chunk=chunk, score=score) for score, chunk in ordered[:top_k]]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(y * y for y in b) ** 0.5
    return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0
