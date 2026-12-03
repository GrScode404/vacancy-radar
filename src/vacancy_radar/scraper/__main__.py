"""Запуск: uv run --env-file .env python -m vacancy_radar.scraper"""

import gzip
import logging
import os
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, assert_never

import httpx
import psycopg

from vacancy_radar.db import connect
from vacancy_radar.scraper.cache import needs_fetch, read_entry, write_entry
from vacancy_radar.scraper.extract import extract_job_posting, is_archived
from vacancy_radar.scraper.fetch import (
    Blocked,
    Failed,
    NotFound,
    Ok,
    Redirect,
    Unexpected,
    fetch_page,
    make_client,
)
from vacancy_radar.scraper.pipeline import parse_vacancy
from vacancy_radar.scraper.sitemap import SitemapEntry, newest_first, parse_sitemap
from vacancy_radar.scraper.store import upsert_raw_vacancy

logger = logging.getLogger(__name__)

_SITEMAP_URL = "https://career.habr.com/sitemap_vacancies.xml.gz"
_CACHE_DIR = Path("data/cache/habr")
_SITEMAP_COPY = "sitemap_vacancies.xml"  # распакованная копия — для глаз и разбора
_GZIP_MAGIC = b"\x1f\x8b"
_LIMIT = 5  # временно: первый живой запуск; станет --limit (решение 4)
_REFRESH = False  # временно: станет --refresh (решение 4)
_MAX_FAILURES_IN_ROW = 5

# Строка 1 сводки — откуда страница; каждая вакансия ровно в одном счётчике.
type PageSource = Literal[
    "fetched", "cached", "not_found", "failed", "suspicious", "other"
]
_SOURCES = ("fetched", "cached", "not_found", "failed", "suspicious", "other")
# Строка 2 — что стало со страницей; только для fetched + cached.
_RESULTS = ("archived", "inserted", "updated", "unchanged", "duplicate", "skipped")


class _StopRun(Exception):
    """Прогон надо остановить; причина — в тексте. Ловит main."""


@dataclass(frozen=True, slots=True)
class _Page:
    """Страница, которую можно обрабатывать дальше: вакансия или архив."""

    html: str
    archived: bool


def _configure_logging() -> None:
    level = os.environ.get("LOG_LEVEL", "").strip().upper() or "INFO"
    if level not in logging.getLevelNamesMapping():
        raise SystemExit(
            f"LOG_LEVEL={level!r}: ожидается DEBUG, INFO, WARNING или ERROR"
        )
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )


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


def _decode(content: bytes, url: str) -> str | None:
    """Байты страницы → текст, строго UTF-8. None — не декодируется (warning)."""
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError as exc:
        logger.warning("Не UTF-8, пропуск: %s: %s", url, exc)
        return None


def _page_kind(html: str) -> Literal["vacancy", "archived", "suspicious"]:
    """Что за страница: есть JSON-LD → вакансия; плашка → архив; иначе — странная."""
    if extract_job_posting(html) is not None:
        return "vacancy"
    if is_archived(html):
        return "archived"
    return "suspicious"


def _obtain_page(
    client: httpx.Client, cache_dir: Path, entry: SitemapEntry
) -> tuple[PageSource, _Page | None]:
    """Страница вакансии из кеша или из сети. Page — только для fetched / cached.

    Свежая страница попадает в кеш, только если похожа на вакансию или архив.
    Blocked → _StopRun.
    """
    url = entry.url
    cached = read_entry(cache_dir, entry.external_id)
    source: PageSource
    if cached is not None and not needs_fetch(
        cached.meta, entry.lastmod, refresh=_REFRESH
    ):
        source = "cached"
        content = cached.html
    else:
        outcome = fetch_page(client, url)
        match outcome:
            case Ok(content=content, charset=charset):
                if charset is not None and charset.lower() != "utf-8":
                    logger.warning("charset=%s вместо utf-8: %s", charset, url)
                source = "fetched"
            case NotFound():
                logger.info("404, вакансии нет: %s", url)
                return "not_found", None
            case Failed(reason=reason):
                logger.warning("Не скачано (%s): %s", reason, url)
                return "failed", None
            case Blocked(status=status):
                raise _StopRun(f"сайт не пускает: HTTP {status} на {url}")
            case Redirect(location=location):
                logger.warning("Редирект на %s, пропуск: %s", location, url)
                return "other", None
            case Unexpected(status=status):
                logger.warning("HTTP %s, пропуск: %s", status, url)
                return "other", None
            case _:
                assert_never(outcome)

    html = _decode(content, url)
    if html is None:
        return "suspicious", None
    kind = _page_kind(html)
    if kind == "suspicious":
        logger.warning(
            "Не похоже на вакансию (%s, %d байт): %s", source, len(content), url
        )
        return "suspicious", None
    if source == "fetched":
        write_entry(cache_dir, entry.external_id, content, entry.lastmod)
    return source, _Page(html=html, archived=kind == "archived")


def _run(
    client: httpx.Client,
    conn: psycopg.Connection[tuple[Any, ...]],
    counts: Counter[str],
) -> None:
    """Весь прогон: карта → страницы → база. Счётчики — в counts."""
    sitemap = parse_sitemap(_download_sitemap(client, _CACHE_DIR))
    failures_in_row = 0
    for entry in newest_first(sitemap)[:_LIMIT]:
        source, page = _obtain_page(client, _CACHE_DIR, entry)
        counts[source] += 1
        if source in ("failed", "suspicious"):
            failures_in_row += 1
            if failures_in_row >= _MAX_FAILURES_IN_ROW:
                raise _StopRun(
                    f"{failures_in_row} неудач подряд, последняя: {entry.url}"
                )
        elif source != "other":
            failures_in_row = 0

        if page is None:
            continue
        if page.archived:
            counts["archived"] += 1
            logger.info("В архиве: %s", entry.url)
            continue
        vacancy = parse_vacancy(entry.url, page.html)
        if vacancy is None:
            counts["skipped"] += 1
            continue
        result = upsert_raw_vacancy(conn, vacancy)
        counts[result] += 1
        if result == "duplicate":
            logger.info("Дубль по тексту, не записан: %s", vacancy.url)


def _log_summary(counts: Counter[str]) -> None:
    logger.info("Страницы: %s", " ".join(f"{k}={counts[k]}" for k in _SOURCES))
    logger.info("Вакансии: %s", " ".join(f"{k}={counts[k]}" for k in _RESULTS))
    pages = counts["fetched"] + counts["cached"]
    handled = sum(counts[k] for k in _RESULTS)
    if handled != pages:
        logger.warning("Сводка не сходится: страниц %d, обработано %d", pages, handled)


def main() -> None:
    _configure_logging()
    counts: Counter[str] = Counter()
    try:
        with make_client() as client, connect() as conn:
            _run(client, conn, counts)
    except _StopRun as stop:
        logger.error("Прогон остановлен: %s", stop)
        raise SystemExit(1) from None
    finally:
        _log_summary(counts)


if __name__ == "__main__":
    main()
