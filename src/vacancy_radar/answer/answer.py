"""Ответ на вопрос: поиск → контекст → модель → проверка номеров (этап 4)."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

import psycopg
from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_postgres import PGVectorStore

from vacancy_radar.answer.citations import Source, pick_sources
from vacancy_radar.answer.context import render_context
from vacancy_radar.answer.prompt import Answer, build_messages
from vacancy_radar.search.filters import SearchFilters
from vacancy_radar.search.search import Found, search

logger = logging.getLogger(__name__)

MODEL_NAME = "qwen3:8b"
NUM_CTX = 16384  # окно: вход и ответ вместе
MAX_OUTPUT_TOKENS = 4096  # размышление + JSON; без предела возможна петля
# Без размышления модель брала неподходящие вакансии и пропускала верные
REASONING = True

NOT_FOUND = "Не нашёл подходящих вакансий."
FILTER_NOTE = "Искал только среди вакансий, где заданные условия указаны."


class AnswerError(Exception):
    """Модель не вернула ответ по схеме (например, упёрлась в предел токенов)."""


@dataclass(frozen=True)
class Reply:
    """Готовый ответ на вопрос."""

    found: bool
    text: str
    sources: list[Source]


def make_chat_model(*, reasoning: bool = REASONING) -> BaseChatModel:
    """Модель с общими настройками, без схемы ответа."""
    return init_chat_model(
        MODEL_NAME,
        model_provider="ollama",
        temperature=0,
        num_ctx=NUM_CTX,
        num_predict=MAX_OUTPUT_TOKENS,
        reasoning=reasoning,
    )


def make_model(*, reasoning: bool = REASONING) -> Runnable[Any, Any]:
    """Модель со structured output. Создаётся один раз, не на каждый вопрос."""
    model = make_chat_model(reasoning=reasoning)
    return model.with_structured_output(Answer, include_raw=True)


def _log_usage(raw: AIMessage) -> None:
    usage = raw.usage_metadata
    if usage is None:
        return
    logger.info(
        "токены: вход %d, выход %d", usage["input_tokens"], usage["output_tokens"]
    )
    if usage["input_tokens"] > NUM_CTX - MAX_OUTPUT_TOKENS:
        logger.warning("вход почти заполнил окно: начало промпта могло обрезаться")


def generate(model: Runnable[Any, Any], question: str, found: Sequence[Found]) -> Reply:
    """Ответ модели по найденным вакансиям. База не нужна.

    Ответ не по схеме — AnswerError.
    """
    if not found:
        return Reply(found=False, text=NOT_FOUND, sources=[])
    result = model.invoke(build_messages(render_context(found), question))
    _log_usage(result["raw"])
    answer: Answer | None = result["parsed"]
    if answer is None:
        raise AnswerError("ответ модели не по схеме") from result["parsing_error"]
    if not answer.found:
        return Reply(found=False, text=answer.answer, sources=[])
    sources = pick_sources(answer.answer, found)
    if not sources:
        logger.warning("found = true, но ни одного верного номера: %r", answer.answer)
    return Reply(found=True, text=answer.answer, sources=sources)


def _hides_unknown(filters: SearchFilters) -> bool:
    """Есть ли условие, которое прячет вакансии с неизвестным значением поля."""
    return filters.stack is not None or any(
        values is not None and "unknown" not in values
        for values in (filters.grade, filters.work_format)
    )


def ask(
    conn: psycopg.Connection[tuple[Any, ...]],
    store: PGVectorStore,
    model: Runnable[Any, Any],
    question: str,
    filters: SearchFilters,
    *,
    query: str | None = None,
) -> Reply:
    """Весь путь: вопрос и фильтры → ответ с источниками.

    query — что искать, если это не сам вопрос (запрос агента);
    на question отвечает модель.
    """
    found = search(conn, store, question if query is None else query, filters)
    reply = generate(model, question, found)
    if _hides_unknown(filters):
        reply = replace(reply, text=f"{reply.text}\n\n{FILTER_NOTE}")
    return reply
