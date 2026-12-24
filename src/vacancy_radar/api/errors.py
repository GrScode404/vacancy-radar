"""Сбои → коды HTTP: причина — в лог, клиенту — короткое сообщение."""

import logging
from collections.abc import Callable

import httpx
import ollama
import psycopg
import sqlalchemy.exc
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from vacancy_radar.answer.answer import AnswerError

logger = logging.getLogger(__name__)

# Что бросают библиотеки → что получит клиент. Нет в списке — 500, наша ошибка
_ERRORS: dict[type[Exception], tuple[int, str]] = {
    AnswerError: (502, "Модель вернула некорректный ответ."),
    # Ollama: не запущена / оборвала соединение / ответила ошибкой
    ConnectionError: (503, "Модель недоступна."),
    httpx.TransportError: (503, "Модель недоступна."),
    ollama.ResponseError: (503, "Модель недоступна."),
    # База: через psycopg (фильтр по stack) и через SQLAlchemy (PGVectorStore)
    psycopg.OperationalError: (503, "База недоступна."),
    sqlalchemy.exc.OperationalError: (503, "База недоступна."),
}


def _make_handler(
    status: int, message: str
) -> Callable[[Request, Exception], JSONResponse]:
    """Обработчик со своим кодом и сообщением."""

    def handle(request: Request, exc: Exception) -> JSONResponse:
        # У AnswerError подробности — в причине (raise … from)
        logger.error("%d %s Причина: %r", status, message, exc.__cause__ or exc)
        return JSONResponse(status_code=status, content={"detail": message})

    return handle


def add_error_handlers(app: FastAPI) -> None:
    """Подключает к приложению обработчики всех сбоев из _ERRORS."""
    for error, (status, message) in _ERRORS.items():
        app.add_exception_handler(error, _make_handler(status, message))
