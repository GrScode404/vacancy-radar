"""Свёртка копий одной вакансии в группу по правилам D2 (этап 3).

Копии — вакансии с одинаковым ключом group_key (body.py). Поля модели берутся
только у копий без ошибки разбора; ссылки и даты — у всех копий.
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from vacancy_radar.extraction.normalize import normalize_stack

logger = logging.getLogger(__name__)

_UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Member:
    """Одна копия: raw_vacancies + vacancies."""

    raw_vacancy_id: int
    url: str
    published_at: date | None
    title: str
    company: str | None
    salary_from: int | None
    salary_to: int | None
    currency: str | None
    grade: str | None
    work_format: str | None
    stack: list[str] | None
    location: list[str] | None
    error: str | None


@dataclass(frozen=True, slots=True)
class Group:
    """Строка vacancy_groups. Имена полей = имена колонок."""

    group_key: str
    raw_vacancy_ids: list[int]
    urls: list[str]
    title: str
    company: str | None
    grade: str | None
    work_format: str | None
    stack: list[str] | None
    salary_from: int | None
    salary_to: int | None
    currency: str | None
    location: list[str] | None
    published_at: date | None


def fold(group_key: str, members: Sequence[Member]) -> Group:
    """Группа из копий. Пустой список — ValueError."""
    if not members:
        raise ValueError(f"группа {group_key[:12]} без копий")
    ordered = sorted(members, key=lambda m: m.raw_vacancy_id)
    ok = [m for m in ordered if m.error is None]
    # Зарплата из текста (LLM) есть только у копий без ошибки; если таких нет,
    # остаётся зарплата шапки (JSON-LD) — она есть и у копии с ошибкой.
    salary_from, salary_to, currency = _same(
        group_key,
        "salary",
        [(m.salary_from, m.salary_to, m.currency) for m in ok or ordered],
    )
    dates = [m.published_at for m in ordered if m.published_at is not None]
    return Group(
        group_key=group_key,
        raw_vacancy_ids=[m.raw_vacancy_id for m in ordered],
        urls=[m.url for m in ordered],
        # title и company — часть ключа группы, у копий совпадают
        title=ordered[0].title,
        company=ordered[0].company,
        grade=_concrete(group_key, "grade", [m.grade for m in ok]),
        work_format=_concrete(group_key, "work_format", [m.work_format for m in ok]),
        stack=normalize_stack([s for m in ok for s in m.stack or []]) if ok else None,
        salary_from=salary_from,
        salary_to=salary_to,
        currency=currency,
        location=_union(m.location for m in ok) if ok else None,
        published_at=max(dates, default=None),
    )


def _concrete(group_key: str, field: str, values: Sequence[str | None]) -> str | None:
    """Конкретное значение выигрывает у unknown; два разных конкретных → unknown."""
    if not values:
        return None  # у всех копий ошибка разбора
    concrete = sorted({v for v in values if v is not None and v != _UNKNOWN})
    if len(concrete) > 1:
        logger.warning(
            "группа %s: %s расходится %s → unknown", group_key[:12], field, concrete
        )
        return _UNKNOWN
    return concrete[0] if concrete else _UNKNOWN


def _same[T](group_key: str, field: str, values: Sequence[T]) -> T:
    """Значение, которое по правилу D2 у копий одинаковое; расхождение — WARNING."""
    first = values[0]
    if any(v != first for v in values[1:]):
        logger.warning(
            "группа %s: %s расходится %s, беру первое", group_key[:12], field, values
        )
    return first


def _union(lists: Iterable[list[str] | None]) -> list[str] | None:
    """Объединение без повторов, порядок первого появления; пусто — None."""
    merged = dict.fromkeys(item for items in lists for item in items or [])
    return list(merged) or None
