"""Что принимает POST /ask. Ответ — Reply из answer/answer.py."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from vacancy_radar.search.filters import SearchFilters

# Длинный вопрос вытеснил бы вакансии из окна модели
MAX_QUESTION_CHARS = 1000

Question = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS
    ),
]


class AskRequest(BaseModel):
    """Вопрос и необязательные условия поиска."""

    # forbid: "filter" вместо "filters" — ошибка, а не поиск без условий
    model_config = ConfigDict(extra="forbid")

    question: Question
    filters: SearchFilters = Field(default_factory=SearchFilters)
