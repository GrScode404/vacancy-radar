"""Запуск: uv run --env-file .env python -m vacancy_radar.scraper"""

import logging
import os
from collections import Counter
from pathlib import Path

from vacancy_radar.db import connect
from vacancy_radar.scraper.pipeline import parse_vacancy
from vacancy_radar.scraper.store import upsert_raw_vacancy

logger = logging.getLogger(__name__)

# Временно: два сохранённых образца. На шаге скачивания здесь будет сеть.
_SAMPLES = [
    (Path("data/sample.html"), "https://career.habr.com/vacancies/1000170621"),
    (Path("data/sample2.html"), "https://career.habr.com/vacancies/1000168291"),
]
_OUTCOMES = ("inserted", "updated", "unchanged", "duplicate", "skipped")


def _configure_logging() -> None:
    level = os.environ.get("LOG_LEVEL", "").strip().upper() or "INFO"
    if level not in logging.getLevelNamesMapping():
        raise SystemExit(
            f"LOG_LEVEL={level!r}: ожидается DEBUG, INFO, WARNING или ERROR"
        )
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )


def main() -> None:
    _configure_logging()
    counts: Counter[str] = Counter()
    with connect() as conn:
        for path, url in _SAMPLES:
            vacancy = parse_vacancy(url, path.read_text(encoding="utf-8"))
            if vacancy is None:
                counts["skipped"] += 1
                continue
            result = upsert_raw_vacancy(conn, vacancy)
            counts[result] += 1
            if result == "duplicate":
                logger.info("Дубль по тексту, не записан: %s", vacancy.url)
    logger.info("Итог: %s", " ".join(f"{k}={counts[k]}" for k in _OUTCOMES))


if __name__ == "__main__":
    main()
