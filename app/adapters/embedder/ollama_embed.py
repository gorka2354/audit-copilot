"""Адаптер эмбеддингов Ollama (nomic-embed-text) за портом `Embedder`.

Тот же демон Ollama, что и для генерации (`POST /api/embed`) — на мини-ПК.
Батч-векторизация; размерность модели фиксирована (nomic-embed-text → 768).

Здесь же живут инструкционные префиксы задач. Это деталь КОНКРЕТНОЙ модели: у
`nomic-embed-text` они такие, у другой модели другие или их нет — поэтому домен
оперирует `EmbedTask`, а строки лежат тут и больше нигде.
"""

from __future__ import annotations

from typing import cast

import httpx

from app.domain.rag import EmbedTask

_DEFAULT_TIMEOUT = httpx.Timeout(connect=5.0, read=120.0, write=10.0, pool=5.0)

# Префиксы задач nomic-embed-text. Модель обучена с ними; Ollama сама их НЕ добавляет,
# поэтому без явной подстановки асимметричный поиск теряет качество.
_TASK_PREFIX: dict[EmbedTask, str] = {
    EmbedTask.DOCUMENT: "search_document: ",
    EmbedTask.QUERY: "search_query: ",
    EmbedTask.CLASSIFICATION: "classification: ",
}


class EmbedderError(RuntimeError):
    """Ошибка векторизации."""


class OllamaEmbedder:
    """`Embedder` поверх Ollama `/api/embed`."""

    name = "ollama"

    def __init__(
        self,
        model: str = "nomic-embed-text",
        *,
        base_url: str = "http://localhost:11434",
        dimension: int = 768,
        client: httpx.Client | None = None,
        task_prefixes: bool = True,
    ):
        self.model = model
        self.dimension = dimension
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=_DEFAULT_TIMEOUT)
        # `False` — базовая линия ablation: как эмбеддилось до этого инкремента.
        # Существует, чтобы дельту от префиксов можно было ИЗМЕРИТЬ, а не заявить.
        self._task_prefixes = task_prefixes

    def embed(
        self, texts: list[str], *, task: EmbedTask = EmbedTask.DOCUMENT
    ) -> list[list[float]]:
        if not texts:
            return []
        prefix = _TASK_PREFIX[task] if self._task_prefixes else ""
        prefixed = [f"{prefix}{text}" for text in texts]
        try:
            response = self._client.post(
                f"{self._base_url}/api/embed", json={"model": self.model, "input": prefixed}
            )
        except httpx.HTTPError as exc:
            raise EmbedderError(f"Ollama embed transport error: {exc}") from exc

        if response.status_code >= 400:
            raise EmbedderError(f"Ollama embed HTTP {response.status_code}: {response.text[:200]}")

        data = response.json()
        embeddings = data.get("embeddings") if isinstance(data, dict) else None
        if not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise EmbedderError(
                f"Ollama embed: ждали {len(texts)} векторов, получили {data!r}"[:300]
            )
        if any(len(vec) != self.dimension for vec in embeddings):
            got = len(embeddings[0]) if embeddings else "?"
            raise EmbedderError(
                f"Ollama embed: размерность ≠ {self.dimension} "
                f"(модель {self.model} вернула {got}) — проверь embed_dimension/схему"
            )
        return cast(list[list[float]], embeddings)

    def close(self) -> None:
        self._client.close()
