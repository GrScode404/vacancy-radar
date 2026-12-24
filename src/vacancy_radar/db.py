"""Подключение к Postgres."""

import os
from typing import Any

import psycopg
from sqlalchemy import URL, make_url

# DATABASE_URL берётся из окружения, .env подгружает `uv run --env-file .env`.
# Намеренно без python-dotenv / pydantic-settings: ради одной переменной
# зависимость не нужна. Перейти на pydantic-settings, когда настроек станет больше.
_DATABASE_URL_ENV = "DATABASE_URL"


def _database_url() -> str:
    """DATABASE_URL из окружения. Не задан — RuntimeError."""
    url = os.environ.get(_DATABASE_URL_ENV, "").strip()
    if not url:
        raise RuntimeError(
            f"{_DATABASE_URL_ENV} не задан: запускай через "
            "`uv run --env-file .env …` или цели make"
        )
    return url


def connect() -> psycopg.Connection[tuple[Any, ...]]:
    """Подключение к базе проекта. Нет DATABASE_URL — RuntimeError."""
    return psycopg.connect(_database_url())


def sqlalchemy_url() -> URL:
    """Тот же адрес для SQLAlchemy (PGEngine): с явным драйвером psycopg 3."""
    return make_url(_database_url()).set(drivername="postgresql+psycopg")
