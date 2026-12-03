"""Разбор карты сайта Хабр Карьеры: XML sitemap → вакансии с датой обновления."""

import logging
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from vacancy_radar.scraper.extract import external_id_from_url

logger = logging.getLogger(__name__)

# Пространство имён протокола sitemaps.org: без него ElementTree не найдёт теги.
_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
# Нижняя граница для записей без lastmod: с поясом, чтобы сравнивалась с остальными.
_OLDEST = datetime.min.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class SitemapEntry:
    url: str
    external_id: str
    lastmod: datetime | None


def _parse_lastmod(value: str) -> datetime:
    """Дата из <lastmod> (W3C Datetime ⊂ ISO 8601) → datetime с поясом.

    ValueError, если строка не разбирается: логирует вызывающий код, он знает URL.
    """
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        # Протокол разрешает голую дату ("2026-11-23"). Без пояса такую дату
        # нельзя сравнить с датой с поясом (TypeError), поэтому считаем её UTC:
        # для сортировки ошибка в несколько часов не важна.
        moment = moment.replace(tzinfo=UTC)
    return moment


def _recency(entry: SitemapEntry) -> tuple[bool, datetime]:
    """Ключ «насколько свежая запись»: больше значит новее.

    Запись без lastmod считается самой старой.
    """
    return (entry.lastmod is not None, entry.lastmod or _OLDEST)


def parse_sitemap(content: bytes) -> list[SitemapEntry]:
    """Распакованный XML карты (<urlset>) → вакансии в порядке карты.

    Записи, которые не являются вакансиями, отбрасываются. Если external_id
    встречается повторно, остаётся запись с более новым lastmod.
    ValueError, если корень не <urlset>; ET.ParseError, если это не XML.
    """
    root = ET.fromstring(content)
    if root.tag != f"{{{_NS['sm']}}}urlset":
        raise ValueError(f"ожидался <urlset> карты сайта, а корень — {root.tag!r}")

    entries: dict[str, SitemapEntry] = {}
    total = 0
    for node in root.iterfind("sm:url", _NS):
        total += 1
        url = node.findtext("sm:loc", default="", namespaces=_NS).strip()
        external_id = external_id_from_url(url)
        if external_id is None:
            continue  # посадочная SEO-страница и т.п.; их тысячи, по одной не логируем

        lastmod = None
        raw_lastmod = node.findtext("sm:lastmod", default="", namespaces=_NS).strip()
        if raw_lastmod:
            try:
                lastmod = _parse_lastmod(raw_lastmod)
            except ValueError:
                logger.warning("Не разобрал lastmod %r у %s", raw_lastmod, url)

        entry = SitemapEntry(url=url, external_id=external_id, lastmod=lastmod)
        previous = entries.get(external_id)
        if previous is not None:
            logger.warning(
                "Вакансия %s в карте повторно: lastmod %s и %s",
                external_id,
                previous.lastmod,
                entry.lastmod,
            )
            if _recency(entry) <= _recency(previous):
                continue
        entries[external_id] = entry

    logger.info("Карта сайта: записей %d, вакансий %d", total, len(entries))
    return list(entries.values())


def newest_first(entries: Iterable[SitemapEntry]) -> list[SitemapEntry]:
    """Порядок обхода: от новых к старым по lastmod, без lastmod — в конце."""
    return sorted(entries, key=_recency, reverse=True)
