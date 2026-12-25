"""Инструменты агента: описание для модели → вызов нашей функции → текст."""

from langchain.tools import tool

from vacancy_radar.agent.salary_text import render_salary_stats
from vacancy_radar.db import connect
from vacancy_radar.search.filters import Grade, SearchFilters, WorkFormat
from vacancy_radar.stats.salary import salary_stats

# По этому тексту модель решает, вызывать ли инструмент
SALARY_STATS_DESCRIPTION = """\
Считает статистику по всей базе вакансий: сколько вакансий подходит под условия \
и какие в них зарплаты (медиана, минимум, максимум по каждой валюте).

Используй для вопросов «сколько платят», «какая медианная зарплата», \
«сколько вакансий».
Примеры: «Какая медианная зарплата у senior?», «Сколько вакансий с Kafka?»

Условия — только грейд, формат работы и технологии. По профессии или должности \
(аналитик, тестировщик, разработчик), городу и компании считать не умеет: \
в таких случаях не вызывай его, а скажи пользователю, что такой статистики нет.

Исключение: в названии должности есть технология. Например, \
в «Python-разработчик» это Python. Тогда считай по технологии, но скажи \
пользователю, что в расчёт вошли все вакансии с Python, а не только разработчики.

Не показывает сами вакансии: чтобы найти их или узнать, что в них написано, \
используй search_vacancies.\
"""


@tool(
    "salary_stats",
    description=SALARY_STATS_DESCRIPTION,
    args_schema=SearchFilters,
)
def salary_stats_tool(
    grade: list[Grade] | None = None,
    work_format: list[WorkFormat] | None = None,
    stack: list[str] | None = None,
) -> str:
    """Статистика зарплат текстом. Подключение к базе — новое на каждый вызов."""
    filters = SearchFilters(grade=grade, work_format=work_format, stack=stack)
    with connect() as conn:
        stats = salary_stats(conn, filters)
    return render_salary_stats(stats, filters)
