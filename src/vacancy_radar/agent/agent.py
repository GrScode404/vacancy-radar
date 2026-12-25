"""Агент: модель сама выбирает инструмент под вопрос (этап 5)."""

from typing import Any

from langchain.agents import AgentState, create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    ModelCallLimitMiddleware,
    after_agent,
)
from langchain.messages import ToolMessage
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_postgres import PGVectorStore
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime

from vacancy_radar.agent.tools import make_search_tool, salary_stats_tool

# Обычно хватает двух вызовов: выбор и пересказ. Ещё два — на исправление ошибок
MAX_MODEL_CALLS = 4

# Когда вызывать каждый инструмент — в его описании (tools.py), здесь не повторяем
SYSTEM_PROMPT = """\
Ты помощник по базе вакансий. Отвечай на вопросы о вакансиях и зарплатах \
только по результатам инструментов, а не по своим знаниям.

Если ни один инструмент не подходит, не вызывай никакой. Скажи, что ответить \
не можешь, и коротко напиши, о чём можно спросить: найти вакансии, узнать, \
что в них написано, посчитать вакансии и зарплаты по грейду, формату работы \
и технологиям.

Если вопрос требует сразу и статистики, и поиска вакансий, вызови только \
salary_stats, а в ответе предложи спросить о самих вакансиях отдельно.

Когда пересказываешь результат salary_stats:
- числа и валюты передавай точно, ничего не пересчитывай;
- назови условия, по которым считали;
- сохрани все оговорки: по скольким вакансиям посчитано, что не учтено, \
что данных мало.

Отвечай по-русски, коротко, без вступлений.\
"""


@after_agent(can_jump_to=["model"])
def retry_failed_tool(
    state: AgentState[Any], runtime: Runtime[Any]
) -> dict[str, Any] | None:
    """Вызов инструмента не удался — вернуть ошибку модели, чтобы исправилась.

    Без этого return_direct отдал бы текст ошибки пользователю.
    """
    last = state["messages"][-1]
    if isinstance(last, ToolMessage) and last.status == "error":
        return {"jump_to": "model"}
    return None


def make_agent(
    model: BaseChatModel,
    *,
    store: PGVectorStore,
    answer_model: Runnable[Any, Any],
) -> CompiledStateGraph[Any, Any, Any, Any]:
    """Агент с двумя инструментами. Создаётся один раз, не на каждый вопрос.

    model выбирает инструмент и пересказывает статистику;
    store и answer_model нужны search_vacancies: поиск и ответ по вакансиям.
    """
    # Аннотация нужна mypy: у двух middleware разные типы состояния
    middleware: list[AgentMiddleware[Any, Any, Any]] = [
        retry_failed_tool,
        ModelCallLimitMiddleware(run_limit=MAX_MODEL_CALLS, exit_behavior="error"),
    ]
    return create_agent(
        model,
        tools=[make_search_tool(store, answer_model), salary_stats_tool],
        system_prompt=SYSTEM_PROMPT,
        middleware=middleware,
    )
