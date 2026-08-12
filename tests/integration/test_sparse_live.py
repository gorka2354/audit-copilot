"""Живой полнотекстовый поиск на настоящем Postgres — ядро починки sparse.

Намеренно НЕ требует эмбеддингов: корректность полнотекста от них не зависит, а
поднимать Ollama ради этого значило бы сделать тест непрогоняемым в CI. Чанки кладутся
с фиктивными векторами, проверяется только `search_text`.

Это единственное место, где семантика `to_tsquery`/`ts_rank_cd` проверяется по-настоящему:
офлайновый стор ранжирует другой функцией и заявляет об этом прямо, поэтому «зелёный
офлайн-гейт» ничего не говорит о живом sparse.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from app.adapters.vectorstore.pgvector_store import PgVectorStore
from app.config import get_settings
from app.domain.rag import Chunk
from app.eval.retrieval_gold import GOLD, GOLD_HUMAN
from app.rag.chunk import chunk_text
from app.rag.ingest import collect_vendored_corpus

pytestmark = pytest.mark.integration


@pytest.fixture
def store() -> Iterator[PgVectorStore]:
    import psycopg

    settings = get_settings()
    try:
        psycopg.connect(settings.database_url, autocommit=True, connect_timeout=3).close()
    except Exception as exc:  # noqa: BLE001 — причина уходит в сообщение
        if os.environ.get("CI_REQUIRED_BACKENDS", "").find("pgvector") >= 0:
            pytest.fail(f"pgvector обязателен в этом прогоне, но недоступен: {exc}")
        pytest.skip(f"Postgres недоступен: {exc}")

    pg = PgVectorStore(settings.database_url, dimension=settings.embed_dimension)
    dummy = [0.0] * settings.embed_dimension
    sources: list[str] = []
    for source, text in collect_vendored_corpus():
        chunks: list[Chunk] = chunk_text(text, source)
        pg.replace_source(source, chunks, [dummy] * len(chunks))
        sources.append(source)
    try:
        yield pg
    finally:
        for source in sources:
            pg.replace_source(source, [], [])
        pg.close()


@pytest.mark.parametrize("query", [q for q, _ in GOLD_HUMAN], ids=range(len(GOLD_HUMAN)))
def test_sparse_is_never_empty_on_human_gold(store: PgVectorStore, query: str) -> None:
    """Главная регрессия инкремента, на независимо размеченном наборе.

    До починки `plainto_tsquery` склеивал токены через `&`, поэтому запрос из 7-10 слов
    требовал присутствия ВСЕХ лексем в одном чанке и почти всегда возвращал пусто —
    RRF получал `[dense, []]` и вырождался в чистый dense, продолжая называться гибридом.
    """
    assert store.search_text(query, top_k=5), f"sparse пуст на gold-запросе: {query!r}"


def test_sparse_is_rarely_empty_on_full_gold(store: PgVectorStore) -> None:
    """На полном наборе допускаются единичные пустые ответы — и это не дефект.

    Корпус — русская проза с латинскими терминами. Запрос, у которого ВСЕ значимые слова
    отсутствуют в корпусе как лексемы (например «payout / reset / accrued / taken»),
    лексическим поиском не находится в принципе, и пустой ответ для него корректен —
    такие запросы должен вытягивать dense. Гейтить здесь надо не «никогда не пусто», а
    «не пусто почти всегда»: сломанная AND-семантика роняла в пустоту ~все запросы, и
    порог 90% ловит именно это, не требуя от полнотекста невозможного.
    """
    empty = [q for q, _ in GOLD if not store.search_text(q, top_k=5)]
    ratio = 1 - len(empty) / len(GOLD)
    assert ratio >= 0.9, f"sparse пуст на {len(empty)}/{len(GOLD)} запросах: {empty}"


def test_sparse_ranks_relevant_document_into_top_for_human_gold(store: PgVectorStore) -> None:
    """Мягкая проверка осмысленности: хотя бы половина человеческих запросов попадает.

    Мягкая намеренно — на корпусе из ~10 чанков OR-семантика поднимает много
    нерелевантного, и жёсткий порог кодировал бы размер корпуса, а не качество поиска.
    """
    hits = 0
    for query, relevant in GOLD_HUMAN:
        found = {rc.chunk.source for rc in store.search_text(query, top_k=5)}
        hits += bool(found & set(relevant))
    assert hits >= len(GOLD_HUMAN) // 2, f"sparse попал только в {hits}/{len(GOLD_HUMAN)}"


def test_stopword_only_query_returns_empty_not_error(store: PgVectorStore) -> None:
    """`to_tsquery(cfg, '')` бросает syntax error — пустоту обязан отсекать Python."""
    assert store.search_text("!!! ??? ...", top_k=5) == []
    assert store.search_text("", top_k=5) == []


def test_untrusted_metacharacters_do_not_break_the_parser(store: PgVectorStore) -> None:
    """Запрос агента строится из `Finding.note`, а тот приходит из тела POST /audit."""
    store.search_text("owner's & (call | drop) !x <-> 'quoted' :: ;--", top_k=5)


def test_english_term_finds_russian_prose_chunk(store: PgVectorStore) -> None:
    """Корпус — русская проза с латинскими терминами; запросы английские."""
    results = store.search_text("reentrancy external call", top_k=5)
    assert any(rc.chunk.source == "corpus/reentrancy.md" for rc in results)


def test_schema_drift_is_repaired(store: PgVectorStore) -> None:
    """Смена full-text конфигурации обязана доезжать до существующей БД.

    `ADD COLUMN IF NOT EXISTS` на живой БД молча ничего не делает, а выражение
    generated-колонки обычным ALTER не меняется. Без пересоздания CI на пустом
    контейнере был бы зелёным, а локальная БД искала бы по старому выражению.
    """
    settings = get_settings()
    with store._connection() as conn:  # noqa: SLF001 — тест схемы, доступ намеренный
        conn.execute("ALTER TABLE chunks DROP COLUMN content_tsv")
        conn.execute(
            "ALTER TABLE chunks ADD COLUMN content_tsv tsvector "
            "GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED"
        )
    # Новый store на той же БД обязан заметить чужое выражение и пересоздать колонку.
    repaired = PgVectorStore(settings.database_url, dimension=settings.embed_dimension)
    try:
        with repaired._connection() as conn:  # noqa: SLF001
            row = conn.execute(
                "SELECT pg_get_expr(d.adbin, d.adrelid) FROM pg_attribute a "
                "JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum "
                "WHERE a.attrelid = 'chunks'::regclass AND a.attname = 'content_tsv'"
            ).fetchone()
        assert row is not None
        assert "'english'::regconfig" in row[0]
    finally:
        repaired.close()
