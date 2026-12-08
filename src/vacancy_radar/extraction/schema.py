"""Схема полей вакансии для structured output (этап 2)."""

from typing import Literal

from pydantic import BaseModel, Field


class Vacancy(BaseModel):
    """Поля вакансии, которые LLM извлекает из raw_text.

    Порядок полей = порядок генерации: модель пишет JSON сверху вниз.
    Описания модель видит только через промпт (Ollama не вставляет схему
    в промпт), список полей для промпта собирается из model_fields.
    """

    title: str = Field(
        description="Название вакансии дословно, как в первой строке текста"
    )
    company: str | None = Field(
        description="Компания из строки «Компания: …» в шапке; нет строки — null"
    )
    grade: Literal["junior", "middle", "senior", "lead", "unknown"] = Field(
        description=(
            "Уровень. Тег «Квалификация: …» главнее текста и заголовка; "
            "Intern → junior. Без тега — только если уровень назван словом "
            "(Junior, Middle, Senior, Lead…), иначе unknown"
        )
    )
    stack: list[str] = Field(
        description=(
            "Технологии и инструменты с собственным названием из всего текста "
            "вакансии, включая строку «Навыки». Без понятий, протоколов и soft "
            "skills; нет технологий — пустой список"
        )
    )
    salary_from: int | None = Field(
        description=(
            "Нижняя граница зарплаты в месяц целым числом: число после «от» "
            "или единственное число без «от/до». Если перед числом «до» — null. "
            "Только явно написанная зарплата, иначе null"
        )
    )
    salary_to: int | None = Field(
        description=(
            "Верхняя граница зарплаты в месяц целым числом; одно число "
            "без «от/до» — то же, что salary_from; иначе null"
        )
    )
    currency: str | None = Field(
        description="Код валюты ISO: RUB, USD, EUR; нет зарплаты — null"
    )
    work_format: Literal["remote", "hybrid", "office", "unknown"] = Field(
        description=(
            "Самый удалённый из доступных вариантов: remote — можно полностью "
            "удалённо; hybrid — часть дней в офисе обязательна; office — только "
            "офис или другое место работы; unknown — не сказано или «обсуждается»"
        )
    )
    location: str | None = Field(
        description="Города, где предстоит работать, в именительном падеже через «; », "
        "без страны и региона; нет городов — null"
    )
