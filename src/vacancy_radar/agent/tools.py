"""Инструменты агента: описание для модели → вызов нашей функции → текст."""

from typing import Any

from langchain.messages import HumanMessage
from langchain.tools import BaseTool, ToolRuntime, tool
from langchain_core.runnables import Runnable
from langchain_postgres import PGVectorStore
from pydantic import ConfigDict, Field

from vacancy_radar.agent.salary_text import render_salary_stats
from vacancy_radar.answer.answer import Reply, ask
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


class SearchVacanciesArgs(SearchFilters):
    """Аргументы search_vacancies: фильтры поиска + запрос.

    runtime подставляет LangChain, модель его не видит. Полем он объявлен
    потому, что иначе extra="forbid" принял бы его за лишний аргумент.
    """

    # ToolRuntime — не тип pydantic; остальные настройки — от SearchFilters
    model_config = ConfigDict(arbitrary_types_allowed=True)

    query: str = Field(
        min_length=1,
        description=(
            "Что искать: суть вопроса словами пользователя, одной фразой. "
            "Сохрани профессию, компанию, технологии и условия из вопроса. "
            "Ничего не добавляй от себя."
        ),
    )
    runtime: ToolRuntime[Any, Any]


SEARCH_VACANCIES_DESCRIPTION = """\
Ищет вакансии по смыслу и отвечает на вопрос по их текстам. \
Показывает не больше пяти самых похожих вакансий, со ссылками.

Используй, когда нужно найти вакансии или узнать, что в них написано: \
обязанности, требования, условия, зарплата в конкретной вакансии. \
Искать можно по профессии, компании, технологиям и задачам.
Примеры: «Есть вакансии тестировщика с ДМС?», \
«Чем занимается тимлид DWH в Авито?»

Вызывай, даже если не уверен, что такие вакансии есть: \
если их нет, инструмент сам об этом скажет.

Не подходит для вопросов обо всей базе: «сколько вакансий», «сколько платят», \
«что требуют чаще всего», «где платят больше всего». Для количества и зарплат \
по грейду, формату работы или технологиям используй salary_stats. \
Если он тоже не подходит, не заменяй его поиском, а скажи пользователю, \
что такой статистики нет.\
"""


def _user_question(runtime: ToolRuntime[Any, Any]) -> str:
    """Последнее сообщение пользователя — его вопрос без пересказа агента."""
    for message in reversed(runtime.state["messages"]):
        if isinstance(message, HumanMessage):
            return message.text
    raise ValueError("в состоянии агента нет сообщения пользователя")


def make_search_tool(store: PGVectorStore, model: Runnable[Any, Any]) -> BaseTool:
    """Инструмент search_vacancies поверх готовых хранилища и модели."""

    @tool(
        "search_vacancies",
        description=SEARCH_VACANCIES_DESCRIPTION,
        args_schema=SearchVacanciesArgs,
        return_direct=True,
        response_format="content_and_artifact",
    )
    def search_vacancies(
        query: str,
        runtime: ToolRuntime[Any, Any],
        grade: list[Grade] | None = None,
        work_format: list[WorkFormat] | None = None,
        stack: list[str] | None = None,
    ) -> tuple[str, Reply]:
        """Текст ответа и Reply целиком: ссылки берём из него."""
        question = _user_question(runtime)
        filters = SearchFilters(grade=grade, work_format=work_format, stack=stack)
        with connect() as conn:
            reply = ask(conn, store, model, question, filters, query=query)
        return reply.text, reply

    return search_vacancies
