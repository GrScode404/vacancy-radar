"""Смысловые разделы вакансии (вариант B2b): словарь заголовков."""

import re
from itertools import groupby
from typing import Literal, cast

from bs4 import BeautifulSoup, Tag

from vacancy_radar.indexing.body import split_tags
from vacancy_radar.scraper.extract import html_to_text
from vacancy_radar.scraper.hashing import normalize_for_hash

Section = Literal[
    "duties", "requirements", "nice_to_have", "conditions", "intro", "other", "whole"
]

# Заголовки после _normalize. Выведены на 318 вакансиях базы (2026-12-18);
# «по догадке» — категория выбрана по смыслу, на вакансии глазами не проверена.
_HEADINGS: dict[Section, tuple[str, ...]] = {
    "duties": (
        "обязанности",
        "чем предстоит заниматься",
        "основные задачи",
        "задачи",
        "что нужно будет делать",
        "что предстоит делать",
        "задачи, которые мы доверим тебе",
        "какие задачи вас ждут",
        "чем вы будете заниматься",
        "ваши задачи",
        "что ты будешь делать",
        "и вот, что ты будешь делать",
        "предстоящие задачи",
        "твои задачи на старте",
        "твоя роль в команде",  # по догадке
    ),
    "requirements": (
        "требования",
        "что мы ожидаем от кандидата",
        "профиль успешного кандидата",
        "наши ожидания",
        "мы ожидаем",
        "мы ожидаем от кандидата",
        "мы ожидаем от вас",
        "что мы ждем от кандидата",
        "что ждем от тебя",
        "чего мы ждем от тебя",
        "мы ждем, что вы",
        "что для нас важно",  # по догадке
        "что для этого нужно",  # по догадке
        "от тебя",  # по догадке
        "обязательные навыки",
        "что для этого необходимо",
        "вот, чего мы ждем от тебя",
        "мы ждем, что ты",
        "ожидания от кандидата",
        "ожидания от квалификации",
        "что важно от вас",
        "что мы ждем от специалиста",
        "fit service подойдет тебе если",
        "какие детали важны",  # по догадке
    ),
    "nice_to_have": (
        "будет плюсом",
        "будет преимуществом",
        "преимущество",
        "что поможет тебе в работе",  # по догадке
    ),
    "conditions": (
        "условия",
        "что мы предлагаем",
        "мы предлагаем",
        "что еще вы получите",
        "условия работы",
        "что предлагаем",
        "социальный пакет",  # по догадке
        "нас любят сотрудники, и есть за что",
        "вот, что мы предлагаем тебе",
        "условия и преимущества",
        "5 причин выбрать нас",
        "не просто задачи, а возможности",  # по догадке
        "предлагаем гибкий формат работы",
        "заботимся о здоровье",
        "думаем о каждом",
        "соблюдаем тк рф",
    ),
    "intro": ("о компании и команде",),
}
_SECTION_BY_HEADING = {h: s for s, headings in _HEADINGS.items() for h in headings}

_TRAILING = " :.!?"


def _normalize(heading: str) -> str:
    """Регистр, пробелы, ё, невидимые символы — как для хеша; без «:» в конце."""
    return normalize_for_hash(heading).rstrip(_TRAILING)


_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")
_BOLD_TAGS = ("strong", "b")


def _is_heading(tag: Tag) -> bool:
    """<hN> или <p>, где весь текст жирный (знаки в конце могут быть вне <b>)."""
    if tag.name in _HEADING_TAGS:
        return True
    return all(
        node.find_parent(_BOLD_TAGS) is not None
        for node in tag.find_all(string=True)
        if node.strip().strip(_TRAILING)
    )


# Метка начала раздела: символ из области частного использования Юникода,
# в обычном тексте не встречается
_MARK = "\ue000"
_MARK_RE = re.compile(f"{_MARK}(\\w+){_MARK}")


def _mark_sections(html: str) -> str:
    """HTML, где перед каждым заголовком из словаря стоит абзац-метка."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(("p", *_HEADING_TAGS)):
        section = _SECTION_BY_HEADING.get(_normalize(tag.get_text()))
        if section is not None and _is_heading(tag):
            mark = soup.new_tag("p")
            mark.string = f"{_MARK}{section}{_MARK}"
            tag.insert_before(mark)
    return str(soup)


def split_sections(html: str) -> list[tuple[Section, str]]:
    """Разделы по порядку, без строки тегов; заголовок остаётся в тексте.

    Текст до первого известного заголовка — "other". Соседние разделы одной
    категории склеены.
    """
    # Группа в шаблоне: split даёт [до, раздел, текст, раздел, текст, …]
    first, *rest = _MARK_RE.split(html_to_text(_mark_sections(html)))
    _, first = split_tags(first)
    pieces: list[tuple[Section, str]] = [("other", first.strip())]
    for name, text in zip(rest[::2], rest[1::2], strict=True):
        pieces.append((cast(Section, name), text.strip()))  # имя ставили мы сами
    filled = (piece for piece in pieces if piece[1])
    return [
        (section, "\n".join(text for _, text in group))
        for section, group in groupby(filled, key=lambda piece: piece[0])
    ]
