"""Фикстуры contract-сьюты: один и тот же набор тестов по всем адаптерам `VectorStore`.

Зачем сьюта вообще: семантика класс-фильтра описана трижды — SQL-условием в pgvector,
`Filter`/`FieldCondition` в Qdrant и Python-предикатом в офлайновом сторе. Общий код
вынести нельзя, поэтому DRY здесь достигается по ПОВЕДЕНИЮ: один набор тестов, который
обязаны пройти все три. README продаёт взаимозаменяемость адаптеров как главный аргумент
архитектуры — до этой сьюты её ничто не проверяло.

Скип здесь опасен: пропущенный тест зелёный, а значит сломанный `services:`-блок в CI
неотличим от успеха. Поэтому `CI_REQUIRED_BACKENDS` (через запятую) перечисляет бэкенды,
которые прогон ОБЯЗАН выполнить: для них недоступность — падение, а не скип. CI ставит
туда ровно то, что поднимает сервисами, — сейчас `pgvector`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from app.adapters.vectorstore.memory_store import InMemoryVectorStore
from app.config import get_settings
from app.domain.ports import VectorStore

_BACKENDS = ("memory", "pgvector", "qdrant")


def unavailable(backend: str, reason: str) -> None:
    """Скип — либо падение, если этот бэкенд объявлен обязательным для прогона."""
    raw = os.environ.get("CI_REQUIRED_BACKENDS", "")
    required = {b.strip() for b in raw.split(",") if b.strip()}
    if backend in required:
        pytest.fail(
            f"{backend} объявлен обязательным (CI_REQUIRED_BACKENDS), но недоступен: {reason}"
        )
    pytest.skip(f"{backend} недоступен: {reason}")


@pytest.fixture(params=_BACKENDS)
def store(request: pytest.FixtureRequest) -> Iterator[VectorStore]:
    backend: str = request.param
    settings = get_settings()

    if backend == "memory":
        store: VectorStore = InMemoryVectorStore()
        yield store
        return

    if backend == "pgvector":
        import psycopg

        from app.adapters.vectorstore.pgvector_store import PgVectorStore

        try:
            psycopg.connect(settings.database_url, autocommit=True, connect_timeout=3).close()
        except Exception as exc:  # noqa: BLE001 — причина уходит в сообщение скипа
            unavailable(backend, str(exc)[:120])
        pg = PgVectorStore(settings.database_url, dimension=settings.embed_dimension)
        try:
            _wipe_pg(pg)
            yield pg
            _wipe_pg(pg)
        finally:
            pg.close()
        return

    from app.adapters.vectorstore.qdrant_store import QdrantStore

    try:
        qd = QdrantStore(settings.qdrant_url, dimension=settings.embed_dimension)
    except Exception as exc:  # noqa: BLE001
        unavailable(backend, str(exc)[:120])
    try:
        yield qd
    finally:
        qd.close()


def _wipe_pg(store: VectorStore) -> None:
    """Убрать за собой: таблица общая, и мусор ломал бы соседние тесты."""
    for source in ("contract/a.md", "contract/b.md"):
        store.replace_source(source, [], [])
