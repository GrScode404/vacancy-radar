"""Контекст для модели: найденные вакансии → пронумерованный текст (этап 4).

Чистые функции: без базы и без модели.
"""

import re
from collections.abc import Sequence
from typing import Any

from vacancy_radar.search.search import Found

_WORK_FORMATS = {"remote": "удалённо", "hybrid": "гибрид", "office": "офис"}

# «<» перед vacancy или /vacancy; регистр и пробелы не важны
_OUR_TAG = re.compile(r"<(?=\s*/?\s*vacancy)", re.IGNORECASE)


def defuse(text: str) -> str:
    """Обезвредить наш тег в чужом тексте: «</vacancy>» → «&lt;/vacancy>».

    Иначе вакансия могла бы закрыть свой блок, и остаток её текста
    оказался бы снаружи, рядом с вопросом пользователя.
    """
    return _OUR_TAG.sub("&lt;", text)


def _salary(low: int | None, high: int | None, currency: str | None) -> str | None:
    if low is None and high is None:
        return None
    if high is None:
        amount = f"от {low}"
    elif low is None:
        amount = f"до {high}"
    elif low == high:
        amount = str(low)
    else:
        amount = f"{low}–{high}"
    return amount if currency is None else f"{amount} {currency}"


def render_fields(metadata: dict[str, Any]) -> str:
    """Поля группы строками «Название: значение»; пустые и unknown пропускаем."""
    grade = metadata["grade"]
    values = {
        "Уровень": None if grade == "unknown" else grade,
        "Формат работы": _WORK_FORMATS.get(metadata["work_format"]),
        "Города": ", ".join(metadata["location"] or []),
        "Зарплата": _salary(
            metadata["salary_from"], metadata["salary_to"], metadata["currency"]
        ),
        "Стек": ", ".join(metadata["stack"] or []),
    }
    return "\n".join(f"{name}: {value}" for name, value in values.items() if value)


def render_context(found: Sequence[Found]) -> str:
    """Вакансии с номерами от 1 в порядке выдачи, каждая в своём теге."""
    blocks = []
    for number, item in enumerate(found, start=1):
        # Должность и компания — в начале текста чанка (Ш1)
        parts = [render_fields(item.chunk.metadata), item.chunk.page_content]
        text = defuse("\n\n".join(part for part in parts if part))
        blocks.append(f'<vacancy number="{number}">\n{text}\n</vacancy>')
    return "\n\n".join(blocks)
