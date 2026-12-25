"""Статистика зарплат → текст для модели агента (этап 5).

Чистые функции: без базы и без модели. Оговорки добавляет код, а не модель.
"""

from collections.abc import Sequence

from vacancy_radar.search.filters import SearchFilters
from vacancy_radar.stats.salary import CurrencyStats, SalaryStats

# Столько вакансий в одной валюте или меньше — это ещё не статистика.
# Договорённость, а не расчёт
FEW_VACANCIES = 4


def _any_of(values: Sequence[str]) -> str:
    """["middle", "senior"] → «middle или senior»."""
    return " или ".join("не указан" if v == "unknown" else v for v in values)


def _conditions(filters: SearchFilters) -> str:
    """Применённые условия: по ним видно, что посчитано на самом деле."""
    parts = []
    if filters.grade is not None:
        parts.append(f"грейд {_any_of(filters.grade)}")
    if filters.work_format is not None:
        parts.append(f"формат работы {_any_of(filters.work_format)}")
    if filters.stack is not None:
        parts.append(f"технологии {' и '.join(filters.stack)}")
    return "; ".join(parts) or "нет, вся база"


def _money(amount: int) -> str:
    """240000 → «240 000»."""
    return f"{amount:,}".replace(",", " ")


def _currency_line(stats: CurrencyStats) -> str:
    if stats.vacancies == 1:
        bound = (
            "в ней указана только одна граница («от» или «до»)"
            if stats.one_bound
            else "это середина вилки"
        )
        line = (
            f"{stats.currency}: {_money(stats.median)}, "
            f"единственная вакансия с зарплатой в этой валюте, {bound}."
        )
    else:
        line = (
            f"{stats.currency}: медиана {_money(stats.median)}, "
            f"от {_money(stats.min)} до {_money(stats.max)}, "
            f"вакансий в расчёте: {stats.vacancies}."
        )
    if stats.vacancies <= FEW_VACANCIES:
        line += " Данных слишком мало, это не статистика."
    return line


def _skipped_line(stats: SalaryStats, filters: SearchFilters) -> str:
    fields = [
        name
        for name, values in (
            ("грейд", filters.grade),
            ("формат работы", filters.work_format),
        )
        if values is not None and "unknown" not in values
    ]
    return (
        f"Не учтены вакансии с зарплатой, где не указан {' или '.join(fields)}: "
        f"{stats.skipped_unknown}."
    )


def _instruction(stats: SalaryStats) -> str:
    """Что модель обязана сказать пользователю."""
    if stats.matched == 0:
        return "Скажи пользователю, что таких вакансий в базе нет."
    if not stats.by_currency:
        return "Скажи пользователю, что данных о зарплате нет. Не называй никаких сумм."
    text = "Обязательно скажи пользователю, по скольким вакансиям посчитаны зарплаты"
    if any(c.vacancies <= FEW_VACANCIES for c in stats.by_currency):
        text += ", и предупреди, где данных слишком мало"
    return f"{text}."


def render_salary_stats(stats: SalaryStats, filters: SearchFilters) -> str:
    """Результат инструмента: условия, числа, оговорки, указание модели."""
    lines = [
        f"Условия: {_conditions(filters)}.",
        f"Подошло вакансий: {stats.matched}.",
    ]
    if stats.matched > 0:
        lines.append(f"Из них с зарплатой: {stats.with_salary}.")
    lines += [_currency_line(c) for c in stats.by_currency]
    if stats.skipped_unknown > 0:
        lines.append(_skipped_line(stats, filters))
    lines.append(_instruction(stats))
    return "\n".join(lines)
