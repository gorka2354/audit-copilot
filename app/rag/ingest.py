"""Ingest корпуса знаний по безопасности в векторное хранилище.

Источник — markdown из security-lab (паттерны уязвимостей + логи ханьтов).
Индексация идёт ПОДОКУМЕНТНО через `replace_source`: старые чанки документа
удаляются перед вставкой новых — это исключает orphan-чанки, когда документ
сжался или удалён из корпуса.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from app.domain.ports import Classifier, Embedder, VectorStore
from app.domain.rag import Chunk
from app.rag import frontmatter
from app.rag.chunk import CHUNK_MAX_CHARS, CHUNK_OVERLAP, chunk_text

_EMBED_BATCH = 64

# Vendored корпус знаний в репозитории (публичные паттерны, работает вхолодную).
_VENDORED_CORPUS_DIR = Path(__file__).resolve().parent / "corpus"


def collect_vendored_corpus() -> list[tuple[str, str]]:
    """Собрать vendored-корпус знаний (`app/rag/corpus/**/*.md`) — работает вхолодную.

    Публичные знания о классах уязвимостей: self-contained база для RAG без
    приватного security-lab. Полный корпус движка подключается через `collect_corpus`.

    Обход рекурсивный: вендоренный сторонний материал лежит в подкаталогах по источнику
    (`corpus/swc/`), чтобы провенанс был виден по пути, а не только внутри файла.
    `SOURCE.md` — документация о происхождении, не знание, и в индекс не идёт.
    """
    docs: list[tuple[str, str]] = []
    for md in sorted(_VENDORED_CORPUS_DIR.rglob("*.md"), key=lambda p: p.as_posix()):
        if md.name == "SOURCE.md":
            continue
        rel = md.relative_to(_VENDORED_CORPUS_DIR).as_posix()
        docs.append((f"corpus/{rel}", _read(md)))
    return docs


def collect_corpus(security_lab_path: Path) -> list[tuple[str, str]]:
    """Собрать пары (source, text): паттерны безопасности + логи ханьтов."""
    docs: list[tuple[str, str]] = []

    patterns = security_lab_path / "research" / "patterns"
    if patterns.is_dir():
        for md in sorted(patterns.glob("*.md")):
            docs.append((f"research/patterns/{md.name}", _read(md)))

    hunts = security_lab_path / "hunts"
    if hunts.is_dir():
        for hunt_md in sorted(hunts.glob("*/HUNT.md")):
            docs.append((str(hunt_md.relative_to(security_lab_path)), _read(hunt_md)))

    return docs


def ingest(
    docs: list[tuple[str, str]],
    embedder: Embedder,
    store: VectorStore,
    classifier: Classifier,
    *,
    max_chars: int = CHUNK_MAX_CHARS,
    overlap: int = CHUNK_OVERLAP,
) -> int:
    """Проиндексировать документы (подокументный replace); вернуть число чанков."""
    total = 0
    for source, raw in docs:
        chunks = chunks_for(source, raw, classifier, max_chars=max_chars, overlap=overlap)
        embeddings = _embed_all(embedder, [c.content for c in chunks]) if chunks else []
        store.replace_source(source, chunks, embeddings)
        total += len(chunks)
    return total


def chunks_for(
    source: str,
    raw: str,
    classifier: Classifier,
    *,
    max_chars: int = CHUNK_MAX_CHARS,
    overlap: int = CHUNK_OVERLAP,
) -> list[Chunk]:
    """Чанки документа ровно в том виде, в каком они попадут в индекс.

    Отдельная функция, а не тело цикла, потому что у неё два вызывающих: сам `ingest`
    и `scripts/record_embeddings.py`. Разъедься они — и записанные векторы перестали бы
    соответствовать индексируемым текстам. Ровно это и случилось, когда появился разбор
    front-matter: скрипт резал сырой файл вместе с шапкой, а `ingest` — текст без неё.
    """
    document = frontmatter.parse(raw)
    declared = document.vuln_class
    return [
        replace(chunk, metadata=_chunk_meta(declared, classifier, chunk.content))
        for chunk in chunk_text(document.text, source, max_chars=max_chars, overlap=overlap)
    ]


def _chunk_meta(declared: str | None, classifier: Classifier, content: str) -> dict[str, str]:
    """Класс чанка: объявленный документом, иначе — угаданный классификатором.

    Объявленный выигрывает не из вежливости: для вендоренного документа класс известен
    точно, и прогонять его через эвристику значило бы добавлять ошибку там, где её
    можно не добавлять. Классификатор остаётся для документов без шапки.
    """
    return {"class": declared or classifier.classify(content)}


def _embed_all(embedder: Embedder, texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for start in range(0, len(texts), _EMBED_BATCH):
        out.extend(embedder.embed(texts[start : start + _EMBED_BATCH]))
    return out


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")
