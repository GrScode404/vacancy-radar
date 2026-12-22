"""Разбор raw_text для групп D2: шапка, строка тегов, тело.

Формат raw_text задаёт scraper/extract.build_raw_text (шапка, пустая строка,
описание); строка тегов «Навыки: …» — первая строка описания, если есть.
"""

from dataclasses import dataclass

from vacancy_radar.scraper.hashing import text_hash

_HEADER_END = "\n\n"
_TAGS_PREFIX = "Навыки:"
_CITY_PREFIX = "Город: "


@dataclass(frozen=True, slots=True)
class Parts:
    header: str  # шапка: строки через "\n", первая — должность
    tags: str | None  # строка тегов сайта; None — её нет
    body: str  # описание без строки тегов


def split_raw_text(raw_text: str) -> Parts:
    """Шапка, теги и тело. Нет пустой строки после шапки — ValueError."""
    header, sep, description = raw_text.partition(_HEADER_END)
    if not sep:
        raise ValueError("в raw_text нет пустой строки после шапки")
    tags, body = split_tags(description)
    return Parts(header, tags, body)


def split_tags(description: str) -> tuple[str | None, str]:
    """Описание → (строка тегов сайта или None, остальной текст)."""
    first_line, _, rest = description.partition("\n")
    if first_line.startswith(_TAGS_PREFIX):
        return first_line, rest
    return None, description


def group_key(parts: Parts) -> str:
    """Ключ группы D2: шапка без строки «Город» + тело, через text_hash."""
    title, *lines = parts.header.split("\n")
    kept = [title, *(line for line in lines if not line.startswith(_CITY_PREFIX))]
    return text_hash("\n".join(kept) + _HEADER_END + parts.body)
