"""Настройка логирования для точек входа (скрейпер, разбор вакансий).

Модули пишут в logging.getLogger(__name__) и ничего не настраивают;
setup_logging() вызывается один раз в начале main().
Имя не logging.py — иначе модуль затенит стандартный logging.
"""

import logging
import os


def setup_logging() -> None:
    """Уровень из LOG_LEVEL (по умолчанию INFO), общий формат, тихий httpx."""
    level = os.environ.get("LOG_LEVEL", "").strip().upper() or "INFO"
    if level not in logging.getLevelNamesMapping():
        raise SystemExit(
            f"LOG_LEVEL={level!r}: ожидается DEBUG, INFO, WARNING или ERROR"
        )
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # httpx пишет INFO на каждый запрос: и скрейпер (страницы сайта), и
    # langchain-ollama (запросы к Ollama) — прогресс точки входа показывают сами.
    logging.getLogger("httpx").setLevel(logging.WARNING)
