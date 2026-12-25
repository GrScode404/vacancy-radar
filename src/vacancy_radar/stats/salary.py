"""Статистика зарплат по группам вакансий (vacancy_groups), без LLM.

Одно число на вакансию: указана одна граница — берём её, обе — середину.
Допущение: «от 200» и «до 150» близки к реальной сумме.
"""

from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.rows import class_row

from vacancy_radar.search.filters import SearchFilters

# Общая часть обоих запросов: одно число на вакансию и проверка фильтров.
# Фильтр не задан (NULL) — условие выполнено для любой вакансии.
_CHECKED_SQL = """
WITH g AS (
    SELECT v.currency,
           COALESCE((v.salary_from + v.salary_to) / 2.0,
                    v.salary_from, v.salary_to) AS amount,
           (v.salary_from IS NULL OR v.salary_to IS NULL) AS one_bound,
           COALESCE(v.grade, 'unknown') = 'unknown' AS grade_unknown,
           COALESCE(v.work_format, 'unknown') = 'unknown' AS format_unknown,
           %(grade)s::text[] IS NULL
               OR COALESCE(v.grade, 'unknown') = ANY(%(grade)s::text[])
               AS grade_ok,
           %(work_format)s::text[] IS NULL
               OR COALESCE(v.work_format, 'unknown') = ANY(%(work_format)s::text[])
               AS format_ok,
           %(stack)s::text[] IS NULL
               OR ARRAY(SELECT lower(x) FROM unnest(v.stack) AS x)
                  @> ARRAY(SELECT lower(x) FROM unnest(%(stack)s::text[]) AS x)
               AS stack_ok
    FROM vacancy_groups AS v
)
"""

_COUNTS_SQL = (
    _CHECKED_SQL
    + """
SELECT count(*) FILTER (WHERE grade_ok AND format_ok AND stack_ok) AS matched,
       count(*) FILTER (WHERE grade_ok AND format_ok AND stack_ok
                          AND amount IS NOT NULL) AS with_salary,
       count(*) FILTER (WHERE amount IS NOT NULL AND stack_ok
                          AND NOT (grade_ok AND format_ok)
                          AND (grade_ok OR grade_unknown)
                          AND (format_ok OR format_unknown)) AS skipped_unknown
FROM g
"""
)

_BY_CURRENCY_SQL = (
    _CHECKED_SQL
    + """
SELECT currency,
       count(*) AS vacancies,
       count(*) FILTER (WHERE one_bound) AS one_bound,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY amount))::integer AS median,
       round(min(amount))::integer AS min,
       round(max(amount))::integer AS max
FROM g
WHERE grade_ok AND format_ok AND stack_ok
  AND amount IS NOT NULL
GROUP BY currency
ORDER BY vacancies DESC, currency
"""
)


@dataclass(frozen=True, slots=True)
class CurrencyStats:
    """Зарплаты в одной валюте. Имена полей = имена колонок запроса."""

    currency: str
    vacancies: int
    one_bound: int  # из них указана только одна граница
    median: int
    min: int
    max: int


@dataclass(frozen=True, slots=True)
class SalaryStats:
    """Результат salary_stats: счётчики и статистика по валютам."""

    matched: int  # подошло под фильтры
    with_salary: int  # из них с зарплатой
    skipped_unknown: int  # с зарплатой, но грейд или формат неизвестен
    by_currency: list[CurrencyStats]  # пусто, если зарплат нет


def salary_stats(
    conn: psycopg.Connection[tuple[Any, ...]], filters: SearchFilters
) -> SalaryStats:
    """Зарплаты вакансий, подходящих под фильтры; без фильтров — по всей базе."""
    params = filters.model_dump()
    [(matched, with_salary, skipped_unknown)] = conn.execute(
        _COUNTS_SQL, params
    ).fetchall()
    with conn.cursor(row_factory=class_row(CurrencyStats)) as cur:
        by_currency = cur.execute(_BY_CURRENCY_SQL, params).fetchall()
    return SalaryStats(
        matched=matched,
        with_salary=with_salary,
        skipped_unknown=skipped_unknown,
        by_currency=by_currency,
    )
