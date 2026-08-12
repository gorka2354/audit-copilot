"""Записать эмбеддинги корпуса и gold-запросов в фикстуры для офлайн-eval.

Прогоняет реальную модель ОДИН раз и коммитит векторы, после чего
`tests/unit/test_retrieval_gate.py` считает метрики retrieval вхолодную: без Ollama,
без сети, без ключей. Тот же приём, что `scripts/record_findings.py` для детекторов.

Пишет ДВЕ фикстуры — с инструкционными префиксами задач и без них. Обе нужны, чтобы
дельта от префиксов измерялась, а не заявлялась: без базовой линии строка
«nDCG@5 X → Y» не имеет второго конца.

    uv run python scripts/record_embeddings.py                      # обе схемы
    uv run python scripts/record_embeddings.py --scheme task        # только одну
    OLLAMA_BASE_URL=http://100.81.218.50:11434 uv run python scripts/record_embeddings.py
"""

from __future__ import annotations

import argparse
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from app.adapters.embedder.ollama_embed import OllamaEmbedder
from app.adapters.embedder.replay_embed import ReplayEmbedder, vector_key
from app.config import get_settings
from app.domain.rag import EmbedTask
from app.eval.retrieval_gold import GOLD
from app.rag.classify import KeywordClassifier
from app.rag.ingest import chunks_for, collect_vendored_corpus

_ROUND = 6
"""Знаков после запятой в фикстуре. Косинус на 768 измерениях к 6 знакам нечувствителен,
а файл становится вдвое компактнее и читаемым глазами в диффе."""


def _corpus_chunk_texts() -> list[str]:
    """Тексты чанков ровно в том виде, в каком их увидит `ingest`.

    Через `chunks_for`, а не своей нарезкой: любая копия этой логики рано или поздно
    разъедется с продом, и записанные векторы перестанут соответствовать индексируемым
    текстам — гейт при этом останется зелёным.
    """
    classifier = KeywordClassifier()
    texts: list[str] = []
    for source, raw in collect_vendored_corpus():
        texts.extend(chunk.content for chunk in chunks_for(source, raw, classifier))
    return texts


def _git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        return out.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def record(scheme: str, *, base_url: str, model: str, dimension: int) -> Path:
    """Записать одну фикстуру: `scheme` — `task` (с префиксами) или `none` (базовая линия)."""
    embedder = OllamaEmbedder(
        model,
        base_url=base_url,
        dimension=dimension,
        task_prefixes=(scheme == "task"),
    )
    try:
        vectors: dict[str, list[float]] = {}
        # Документы — тексты чанков; запросы — gold-set. Классификация не нужна:
        # гейт работает на KeywordClassifier (дефолт из config.py), а он детерминирован
        # и эмбеддингов не требует — см. докстринг test_retrieval_gate.
        for texts, task in (
            (_corpus_chunk_texts(), EmbedTask.DOCUMENT),
            ([query for query, _ in GOLD], EmbedTask.QUERY),
        ):
            for text, vector in zip(texts, embedder.embed(texts, task=task), strict=True):
                vectors[vector_key(text, task)] = [round(x, _ROUND) for x in vector]
    finally:
        embedder.close()

    path = ReplayEmbedder.fixture_path(scheme, model)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "meta": {
            "model": model,
            "dim": dimension,
            "prefix_scheme": scheme,
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "git_sha": _git_sha(),
        },
        "vectors": vectors,
    }
    path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description="Запись фикстур эмбеддингов для офлайн-eval")
    parser.add_argument(
        "--scheme",
        choices=["task", "none", "both"],
        default="both",
        help="task — с инструкционными префиксами; none — базовая линия; both — обе",
    )
    args = parser.parse_args()

    settings = get_settings()
    schemes = ["task", "none"] if args.scheme == "both" else [args.scheme]
    for scheme in schemes:
        path = record(
            scheme,
            base_url=settings.ollama_base_url,
            model=settings.embed_model,
            dimension=settings.embed_dimension,
        )
        size_kb = path.stat().st_size / 1024
        print(f"{scheme:>4}: {path} ({size_kb:.0f} КБ)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
