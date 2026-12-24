"""HTTP-обёртка над ask(): POST /ask (этап 4)."""

from collections.abc import AsyncIterator, Iterator
from typing import Annotated, Any

import psycopg
from fastapi import Depends, FastAPI
from langchain_core.runnables import Runnable
from langchain_postgres import PGEngine, PGVectorStore

from vacancy_radar.answer.answer import Reply, ask, make_model
from vacancy_radar.api.errors import add_error_handlers
from vacancy_radar.api.schemas import AskRequest
from vacancy_radar.db import connect, sqlalchemy_url
from vacancy_radar.indexing.vector_store import open_store


async def get_store() -> AsyncIterator[PGVectorStore]:
    """Хранилище: одно на всё приложение, при остановке закрываем его пул."""
    # pool_pre_ping: после перезапуска базы пул сам заменит мёртвые подключения
    engine = PGEngine.from_connection_string(sqlalchemy_url(), pool_pre_ping=True)
    try:
        yield open_store(engine, "whole")
    finally:
        await engine.close()


def get_model() -> Runnable[Any, Any]:
    """Модель: одна на всё приложение."""
    return make_model()


def get_conn() -> Iterator[psycopg.Connection[tuple[Any, ...]]]:
    """Подключение: новое на каждый запрос."""
    with connect() as conn:
        yield conn


StoreDep = Annotated[PGVectorStore, Depends(get_store, scope="lifespan")]
ModelDep = Annotated[Runnable[Any, Any], Depends(get_model, scope="lifespan")]
ConnDep = Annotated[psycopg.Connection[tuple[Any, ...]], Depends(get_conn)]

app = FastAPI(title="Радар вакансий")
add_error_handlers(app)


# def, а не async def: ask() блокирующая, FastAPI выполнит её в пуле потоков
@app.post("/ask")
def post_ask(
    request: AskRequest, conn: ConnDep, store: StoreDep, model: ModelDep
) -> Reply:
    """Ответ на вопрос по вакансиям со ссылками на источники."""
    return ask(conn, store, model, request.question, request.filters)
