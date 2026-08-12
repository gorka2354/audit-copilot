"""Адаптер `Embedder`, воспроизводящий записанные эмбеддинги — для офлайн-eval.

Тот же приём record/replay, что у `ReplayAnalyzer`: реальная модель прогоняется один раз
(`scripts/record_embeddings.py`), векторы коммитятся, и eval считает РЕАЛЬНЫЕ числа
вхолодную — без Ollama, без сети, без ключей. Ревьюер воспроизводит заявленные метрики
на чистой машине.

Ключ фикстуры тегирован ЗАДАЧЕЙ, а не только текстом. Причина конкретная: `ingest()`
отдаёт один и тот же `chunk.content` эмбеддеру дважды — как документ для индекса и как
вход классификатора, — а с task-префиксами это два РАЗНЫХ вектора. При ключе по одному
тексту вторая запись молча затёрла бы первую, гейт остался бы зелёным, и половина
конвейера считала бы на чужом векторе. Побочная выгода: строка префикса живёт только в
`OllamaEmbedder`, и здесь её дублировать не нужно.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from app.domain.rag import EmbedTask

# parents[3] от app/adapters/embedder/replay_embed.py — корень репозитория.
_FIXTURE_DIR = Path(__file__).resolve().parents[3] / "assets" / "eval" / "embeddings"

PrefixScheme = str
"""Схема префиксов, под которую записана фикстура: `none` (сырой текст) или `task`."""


def vector_key(text: str, task: EmbedTask) -> str:
    """Ключ фикстуры: sha256 от пары (задача, текст).

    `\\0` как разделитель — он не встречается в тексте корпуса, поэтому пара
    (задача, текст) кодируется однозначно и коллизия склейки невозможна.
    """
    return hashlib.sha256(f"{task.value}\0{text}".encode()).hexdigest()


class ReplayEmbedderError(RuntimeError):
    """Фикстура не подходит к запросу: неизвестный текст или чужая схема записи."""


class ReplayEmbedder:
    """`Embedder` поверх записанных векторов. На неизвестном входе — отказ, не нули."""

    name = "replay"

    def __init__(self, fixture: Path, *, expect_scheme: PrefixScheme | None = None) -> None:
        if not fixture.exists():
            raise ReplayEmbedderError(
                f"нет фикстуры эмбеддингов {fixture}. Запиши: "
                "uv run python scripts/record_embeddings.py"
            )
        data: dict[str, Any] = json.loads(fixture.read_text(encoding="utf-8"))
        meta = data["meta"]
        self._path = fixture
        self._scheme: PrefixScheme = meta["prefix_scheme"]
        self.model: str = meta["model"]
        self.dimension: int = int(meta["dim"])
        self._vectors: dict[str, list[float]] = data["vectors"]
        if expect_scheme is not None and self._scheme != expect_scheme:
            raise ReplayEmbedderError(
                f"фикстура {fixture.name} записана со схемой префиксов '{self._scheme}', "
                f"а запрошена '{expect_scheme}' — это разные векторы, подмена исказила бы метрику"
            )

    @property
    def prefix_scheme(self) -> PrefixScheme:
        return self._scheme

    def embed(
        self, texts: list[str], *, task: EmbedTask = EmbedTask.DOCUMENT
    ) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            key = vector_key(text, task)
            vector = self._vectors.get(key)
            if vector is None:
                # Молчаливый нулевой вектор превратил бы зелёный гейт в фикцию: метрики
                # выглядели бы правдоподобно, измеряя несуществующую конфигурацию.
                raise ReplayEmbedderError(
                    f"нет записанного вектора для task={task.value} и текста "
                    f"{text[:60]!r}... (ключ {key[:12]}) в {self._path.name}. "
                    "Корпус или gold-set изменились — перезапиши фикстуру: "
                    "uv run python scripts/record_embeddings.py"
                )
            out.append(vector)
        return out

    def close(self) -> None:
        """Ресурсов нет — метод существует для симметрии с сетевыми адаптерами."""

    @staticmethod
    def fixture_path(scheme: PrefixScheme, model: str = "nomic-embed-text") -> Path:
        """Канонический путь фикстуры для (модель, схема префиксов)."""
        return _FIXTURE_DIR / f"{model}.{scheme}.json"
