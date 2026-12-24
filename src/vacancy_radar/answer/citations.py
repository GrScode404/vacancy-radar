"""Номера вакансий в ответе модели → источники со ссылками (этап 4).

Чистые функции: без базы и без модели.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass

from vacancy_radar.search.search import Found

logger = logging.getLogger(__name__)

# [2] или [1, 3]
_CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True)
class Source:
    """Вакансия, на которую сослалась модель."""

    number: int  # как в тексте ответа: [number]
    title: str
    company: str | None
    urls: list[str]  # все копии группы


def cited_numbers(text: str) -> list[int]:
    """Номера из [2] и [1, 3]: без повторов, по возрастанию."""
    return sorted(
        {int(n) for group in _CITATION.findall(text) for n in group.split(",")}
    )


def pick_sources(text: str, found: Sequence[Found]) -> list[Source]:
    """Источники для упомянутых вакансий; номера не из контекста — в WARNING.

    found — тот же список и в том же порядке, что получил render_context.
    """
    sources = []
    for number in cited_numbers(text):
        # Нижняя граница нужна: для [0] found[-1] молча дал бы последнюю вакансию
        if not 1 <= number <= len(found):
            logger.warning(
                "в ответе номер [%d], а вакансий в контексте %d", number, len(found)
            )
            continue
        metadata = found[number - 1].chunk.metadata
        sources.append(
            Source(
                number=number,
                title=metadata["title"],
                company=metadata["company"],
                urls=metadata["urls"],
            )
        )
    return sources
