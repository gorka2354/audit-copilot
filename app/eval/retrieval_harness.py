"""Офлайновый харнесс качества retrieval: конфигурация → метрики, без сети и БД.

Собирает индекс тем же кодом, что и прод (`chunk_text` → `Classifier` → `VectorStore`),
но на записанных эмбеддингах (`ReplayEmbedder`) и в памяти (`InMemoryVectorStore`).
Поэтому числа воспроизводятся на чистой машине, а `tests/unit/test_retrieval_gate.py`
может гейтить их в CI.

## Что здесь честно, а что нет

`dense` — косинус, ровно та же математика, что в проде. Числа сопоставимы, и именно эта
ветвь гейтится.

`sparse`/`hybrid` — считаются через `overlap_score` офлайнового стора, а не через
`ts_rank_cd` Postgres. Это ДРУГАЯ функция ранжирования, поэтому абсолютные hybrid-числа
здесь — не предсказание прода, и гейт их не гейтит. Они нужны для механики: показать, что
RRF действительно смешивает две ветви и что фьюжн детерминирован. Корректность живого
sparse проверяется интеграционным тестом на настоящем Postgres.

`class` — класс-фильтр включается через `retrieve_for_class`. Отдельная ветвь нужна,
потому что `hybrid_retrieve` НЕ передаёт `vuln_class` (см. `app/rag/retrieve.py`), то есть
без этой ветви класс-фильтр не участвовал бы в измерении вообще.

Классификатор здесь — `KeywordClassifier`: он дефолт в `config.py`, детерминирован и не
требует эмбеддингов. Это ещё и снимает конфаунд: будь классификатор эмбеддинговым,
смена схемы префиксов меняла бы метки классов, и дельта префиксов мешалась бы с дрейфом
классификатора.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.adapters.vectorstore.memory_store import InMemoryVectorStore
from app.domain.ports import Classifier, Embedder
from app.eval.retrieval import mrr, ndcg_at_k, recall_at_k
from app.eval.retrieval_gold import GOLD_ASSISTED, GOLD_HUMAN, GoldSet
from app.rag.chunk import chunk_text
from app.rag.classify import KeywordClassifier
from app.rag.ingest import collect_vendored_corpus
from app.rag.retrieve import hybrid_retrieve, retrieve, retrieve_for_class

TOP_K = 5

VARIANTS = ("dense", "sparse", "hybrid", "hybrid+class")


@dataclass(frozen=True, slots=True)
class Scores:
    """Усреднённые метрики по набору запросов."""

    n: int
    recall: float
    ndcg: float
    mrr: float

    def as_dict(self) -> dict[str, float | int]:
        return {"n": self.n, "recall@5": self.recall, "ndcg@5": self.ndcg, "mrr": self.mrr}


@dataclass(frozen=True, slots=True)
class VariantScores:
    """Метрики одной конфигурации поиска, раздельно по происхождению разметки."""

    variant: str
    overall: Scores
    human: Scores
    assisted: Scores


def build_index(embedder: Embedder, classifier: Classifier | None = None) -> InMemoryVectorStore:
    """Проиндексировать vendored-корпус тем же путём, что и прод-`ingest`."""
    classifier = classifier or KeywordClassifier()
    store = InMemoryVectorStore()
    for source, text in collect_vendored_corpus():
        # `replace` — тот же способ проставить класс, что в проде (`app/rag/ingest.py`).
        chunks = [
            replace(chunk, metadata={"class": classifier.classify(chunk.content)})
            for chunk in chunk_text(text, source)
        ]
        if chunks:
            store.replace_source(source, chunks, embedder.embed([c.content for c in chunks]))
    return store


def _ranked_sources(
    query: str, embedder: Embedder, store: InMemoryVectorStore, variant: str, classifier: Classifier
) -> list[str]:
    """Ранжированные источники для одной конфигурации (дедуп с сохранением порядка)."""
    if variant == "dense":
        results = retrieve(query, embedder, store, top_k=TOP_K)
    elif variant == "sparse":
        results = store.search_text(query, top_k=TOP_K)
    elif variant == "hybrid":
        results = hybrid_retrieve(query, embedder, store, top_k=TOP_K)
    elif variant == "hybrid+class":
        guess = classifier.classify(query)
        results = retrieve_for_class(
            query,
            embedder,
            store,
            vuln_class=None if guess == "general" else guess,
            top_k=TOP_K,
        )
    else:
        raise ValueError(f"неизвестная конфигурация retrieval: {variant!r}")
    return list(dict.fromkeys(rc.chunk.source for rc in results))


def score_gold(
    gold: GoldSet,
    embedder: Embedder,
    store: InMemoryVectorStore,
    variant: str,
    classifier: Classifier,
) -> Scores:
    """Посчитать усреднённые метрики по набору gold-пар."""
    if not gold:
        return Scores(n=0, recall=0.0, ndcg=0.0, mrr=0.0)
    recalls, ndcgs, mrrs = [], [], []
    for query, relevant in gold:
        ranked = _ranked_sources(query, embedder, store, variant, classifier)
        recalls.append(recall_at_k(ranked, set(relevant), TOP_K))
        ndcgs.append(ndcg_at_k(ranked, set(relevant), TOP_K))
        mrrs.append(mrr(ranked, set(relevant)))
    n = len(gold)
    return Scores(n=n, recall=sum(recalls) / n, ndcg=sum(ndcgs) / n, mrr=sum(mrrs) / n)


def evaluate(
    embedder: Embedder,
    *,
    variants: tuple[str, ...] = VARIANTS,
    classifier: Classifier | None = None,
) -> list[VariantScores]:
    """Прогнать все конфигурации на одном индексе и вернуть метрики по каждой."""
    classifier = classifier or KeywordClassifier()
    store = build_index(embedder, classifier)
    out: list[VariantScores] = []
    everything = GOLD_HUMAN + GOLD_ASSISTED
    for variant in variants:
        out.append(
            VariantScores(
                variant=variant,
                overall=score_gold(everything, embedder, store, variant, classifier),
                human=score_gold(GOLD_HUMAN, embedder, store, variant, classifier),
                assisted=score_gold(GOLD_ASSISTED, embedder, store, variant, classifier),
            )
        )
    return out
