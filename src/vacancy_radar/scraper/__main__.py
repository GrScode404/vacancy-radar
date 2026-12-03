"""Запуск: uv run --env-file .env python -m vacancy_radar.scraper"""

import gzip
import logging
import os
import zlib
from collections import Counter
from pathlib import Path

import httpx

from vacancy_radar.db import connect
from vacancy_radar.scraper.fetch import Ok, fetch_page
from vacancy_radar.scraper.pipeline import parse_vacancy
from vacancy_radar.scraper.store import upsert_raw_vacancy

logger = logging.getLogger(__name__)

# Временно: два сохранённых образца. На шаге скачивания здесь будет сеть.
_SAMPLES = [
    (Path("data/sample.html"), "https://career.habr.com/vacancies/1000170621"),
    (Path("data/sample2.html"), "https://career.habr.com/vacancies/1000168291"),
]
_OUTCOMES = ("inserted", "updated", "unchanged", "duplicate", "skipped")
_SITEMAP_URL = "https://career.habr.com/sitemap_vacancies.xml.gz"
_CACHE_DIR = Path("data/cache/habr")
_SITEMAP_COPY = "sitemap_vacancies.xml"  # распакованная копия — для глаз и разбора
_GZIP_MAGIC = b"\x1f\x8b"


class _StopRun(Exception):
    """Прогон надо остановить; причина — в тексте. Ловит main (кусок 4)."""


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


def _decompress_sitemap(content: bytes) -> bytes:
    """gzip → XML; если не gzip (httpx уже распаковал или сжатия нет) — как есть."""
    if not content.startswith(_GZIP_MAGIC):
        return content
    try:
        return gzip.decompress(content)
    except (OSError, EOFError, zlib.error) as exc:
        raise _StopRun(f"карта сайта не распаковывается: {exc}") from exc


def _download_sitemap(client: httpx.Client, cache_dir: Path) -> bytes:
    """Скачать карту, распаковать, сохранить копию. Любая неудача → _StopRun."""
    outcome = fetch_page(client, _SITEMAP_URL)
    if not isinstance(outcome, Ok):
        raise _StopRun(f"карта сайта не скачана: {outcome}")
    xml = _decompress_sitemap(outcome.content)
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / _SITEMAP_COPY).write_bytes(xml)
    return xml


if __name__ == "__main__":
    main()
