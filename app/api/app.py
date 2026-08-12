"""Композиционный корень HTTP-слоя: `create_app` + lifespan.

lifespan поднимает тяжёлые адаптеры (пул Postgres, эмбеддер, LLM-роутер,
анализатор) один раз на процесс и кладёт их в `app.state`; зависимости в
`dependencies.py` раздают их по запросам. На shutdown закрывается пул соединений.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager

from fastapi import FastAPI

from app.adapters.analyzer.security_lab import SecurityLabAnalyzer
from app.adapters.embedder.ollama_embed import OllamaEmbedder
from app.adapters.llm.factory import build_router
from app.adapters.vectorstore.factory import build_store
from app.api.errors import register_error_handlers
from app.api.routes import router as api_router
from app.config import get_settings
from app.rag.classify import build_classifier


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # ExitStack регистрирует close по мере создания: если инициализация упадёт на
    # середине (напр. неверный SECURITY_LAB_PATH), уже открытые ресурсы (в первую
    # очередь пул Postgres) закроются, а не утекут. На shutdown — то же самое.
    with ExitStack() as stack:
        store = build_store(settings)
        stack.callback(store.close)
        embedder = OllamaEmbedder(
            settings.embed_model,
            base_url=settings.ollama_base_url,
            dimension=settings.embed_dimension,
        )
        stack.callback(embedder.close)
        router = build_router(settings)
        stack.callback(router.close)
        # Один общий bounded executor на процесс (не на запрос): ограничивает и число
        # qdrant thread-local клиентов, и давление на pgvector-пул под конкуренцией.
        executor = ThreadPoolExecutor(
            max_workers=settings.audit_max_workers, thread_name_prefix="audit"
        )
        stack.callback(executor.shutdown)

        app.state.settings = settings
        app.state.analyzer = SecurityLabAnalyzer.from_path(settings.recon_toolkit_path)
        app.state.embedder = embedder
        app.state.store = store
        app.state.router = router
        app.state.classifier = build_classifier(settings, embedder)
        app.state.executor = executor
        yield


def create_app() -> FastAPI:
    # Без этого под uvicorn/docker вся цепочка аудита нема: uvicorn настраивает только
    # свои логгеры (`uvicorn.*`), root остаётся без хендлеров, и `logging.info` из
    # agent/rag молча отбрасывается. basicConfig — no-op, если root уже настроен, так
    # что хостящее приложение со своим dictConfig этот вызов не перетирает.
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    app = FastAPI(
        title="audit-copilot",
        version="0.1.0",
        summary="AI-аудитор смарт-контрактов: статические детекторы + RAG + агент",
        lifespan=lifespan,
    )
    app.include_router(api_router)
    register_error_handlers(app)
    return app
