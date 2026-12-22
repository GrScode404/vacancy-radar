"""Нарезка группы на чанки (этап 3). Чистые функции: без базы и без модели.

Вариант A — вся вакансия одним чанком (section = "whole").
"""

from dataclasses import dataclass

from vacancy_radar.indexing.sections import Section, split_sections

# Окно bge-m3-8k — 8192 токена, длиннее Ollama молча обрежет. На наших текстах
# ~4,3 символа на токен; предел взят с запасом: хватит и при 2 символах на токен.
MAX_CONTENT_CHARS = 16_000


@dataclass(frozen=True, slots=True)
class Chunk:
    """Один чанк группы. Поля группы добавляются при записи в индекс."""

    section: Section
    chunk_index: int
    content: str  # Ш1: должность + компания + текст


def make_chunk(
    title: str, company: str | None, text: str, *, section: Section, chunk_index: int
) -> Chunk:
    """Чанк с контекстом Ш1. Длиннее MAX_CONTENT_CHARS — ValueError."""
    header = title if company is None else f"{title}\nКомпания: {company}"
    content = f"{header}\n\n{text.strip()}"
    if len(content) > MAX_CONTENT_CHARS:
        raise ValueError(
            f"чанк {section}:{chunk_index} «{title}»: {len(content)} символов, "
            f"предел {MAX_CONTENT_CHARS}"
        )
    return Chunk(section, chunk_index, content)


def chunk_whole(title: str, company: str | None, body: str) -> list[Chunk]:
    """Вариант A: одна группа = один чанк."""
    return [make_chunk(title, company, body, section="whole", chunk_index=0)]


# Не считаются разметкой: есть только они — вакансия идёт целиком (F1)
_NOT_MARKED: frozenset[Section] = frozenset({"intro", "other"})


def chunk_sections(title: str, company: str | None, html: str) -> list[Chunk]:
    """Вариант B2b: чанк на раздел; нет размеченных разделов — один "whole"."""
    sections = split_sections(html)
    if all(section in _NOT_MARKED for section, _ in sections):
        body = "\n".join(text for _, text in sections)
        return chunk_whole(title, company, body)
    return [
        make_chunk(title, company, text, section=section, chunk_index=i)
        for i, (section, text) in enumerate(sections)
    ]
