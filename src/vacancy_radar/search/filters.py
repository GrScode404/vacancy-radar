"""Фильтры поиска: что можно задать в запросе и как это понимает хранилище."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from vacancy_radar.extraction.normalize import normalize_stack

# Значения — как в схеме Vacancy (extraction/schema.py) и CHECK таблиц
Grade = Literal["junior", "middle", "senior", "lead", "unknown"]
WorkFormat = Literal["remote", "hybrid", "office", "unknown"]

StoreFilter = dict[str, dict[str, list[str]]]


class SearchFilters(BaseModel):
    """Условия поиска; поле не задано (None) — условия нет.

    grade, work_format — подходит любое значение из списка;
    stack — нужны все технологии.
    """

    # forbid: опечатка в имени поля — ошибка, а не поиск без фильтра
    model_config = ConfigDict(extra="forbid", frozen=True)

    # description читают модель агента и Swagger
    grade: list[Grade] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Грейд: junior (джун), middle (мидл), senior (сеньор), lead (тимлид). "
            "Можно несколько: подойдёт любой из них. "
            "unknown — грейд в вакансии не указан; передавай, только если "
            "спрашивают именно о таких вакансиях. "
            "Если в вопросе грейда нет, не заполняй."
        ),
    )
    work_format: list[WorkFormat] | None = Field(
        default=None,
        min_length=1,
        description=(
            "Формат работы: remote (удалёнка), hybrid (гибрид), office (офис). "
            "Можно несколько: подойдёт любой из них. "
            "unknown — формат в вакансии не указан; передавай, только если "
            "спрашивают именно о таких вакансиях. "
            "Если в вопросе формата нет, не заполняй."
        ),
    )
    stack: list[str] | None = Field(
        default=None,
        description=(
            "Технологии, например Python или Kafka. "
            "Пиши их латиницей, как принято: «питон» → Python, «кафка» → Kafka. "
            "Если их несколько, в вакансии должны быть все сразу. "
            "Только технологии, без профессий и должностей. "
            "Если в вопросе технологий нет, не заполняй."
        ),
    )

    @field_validator("grade", "work_format", "stack", mode="before")
    @classmethod
    def _wrap_single(cls, value: Any) -> Any:
        """Одно значение без списка — список из него: модель так ошибается."""
        return [value] if isinstance(value, str) else value

    @field_validator("stack")
    @classmethod
    def _normalize_stack(cls, value: list[str] | None) -> list[str] | None:
        """Те же названия, что в базе. Не осталось ни одного — ошибка."""
        if value is None:
            return None
        names = normalize_stack(value)
        if not names:
            raise ValueError("нет ни одной технологии")
        return names


def store_filter(
    filters: SearchFilters, group_keys: list[str] | None
) -> StoreFilter | None:
    """Фильтр в формате PGVectorStore; условий нет — None.

    group_keys — группы, прошедшие фильтр по stack; None — stack не задан.
    """
    conditions: StoreFilter = {}
    if filters.grade is not None:
        conditions["grade"] = {"$in": list(filters.grade)}
    if filters.work_format is not None:
        conditions["work_format"] = {"$in": list(filters.work_format)}
    if group_keys is not None:
        conditions["group_key"] = {"$in": group_keys}
    return conditions or None
