"""Запись разобранных вакансий в таблицу vacancies (этап 2)."""

from dataclasses import asdict, dataclass, fields
from typing import Any

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True, slots=True)
class VacancyRow:
    """Строка vacancies. Имена полей = имена колонок; extracted_at ставит база."""

    raw_vacancy_id: int
    # Итоговые поля
    title: str
    company: str | None
    grade: str | None
    stack: list[str] | None
    salary_from: int | None
    salary_to: int | None
    currency: str | None
    salary_source: str | None
    work_format: str | None
    location: list[str] | None
    # Сырой ответ и цена
    llm_answer: dict[str, Any] | None
    error: str | None
    thinking: str
    input_tokens: int | None
    output_tokens: int | None
    seconds: float
    # Версия
    model: str
    prompt_sha256: str
    reasoning: bool
    raw_hash: str


_COLUMNS = [f.name for f in fields(VacancyRow)]

_UPSERT_SQL = f"""
INSERT INTO vacancies ({", ".join(_COLUMNS)})
VALUES ({", ".join(f"%({c})s" for c in _COLUMNS)})
ON CONFLICT (raw_vacancy_id) DO UPDATE
SET {", ".join(f"{c} = EXCLUDED.{c}" for c in _COLUMNS if c != "raw_vacancy_id")},
    extracted_at = now()
"""


def upsert_vacancy(conn: psycopg.Connection[tuple[Any, ...]], row: VacancyRow) -> None:
    """Вставить разбор вакансии или заменить прежний (одна строка на вакансию)."""
    params = asdict(row)
    if row.llm_answer is not None:
        params["llm_answer"] = Jsonb(row.llm_answer)
    with conn.transaction():
        conn.execute(_UPSERT_SQL, params)


_DONE_SQL = """
SELECT v.raw_vacancy_id
FROM vacancies v
JOIN raw_vacancies r ON r.id = v.raw_vacancy_id
WHERE v.raw_hash = r.hash
  AND v.model = %(model)s
  AND v.prompt_sha256 = %(prompt_sha256)s
  AND v.reasoning = %(reasoning)s
  AND (v.error IS NULL OR NOT %(retry_errors)s)
"""


def done_ids(
    conn: psycopg.Connection[tuple[Any, ...]],
    *,
    model: str,
    prompt_sha256: str,
    reasoning: bool,
    retry_errors: bool,
) -> set[int]:
    """id сырых вакансий, разобранных этой же версией по текущему тексту."""
    params = {
        "model": model,
        "prompt_sha256": prompt_sha256,
        "reasoning": reasoning,
        "retry_errors": retry_errors,
    }
    with conn.transaction():
        rows = conn.execute(_DONE_SQL, params).fetchall()
    return {r[0] for r in rows}


@dataclass(frozen=True, slots=True)
class RawSource:
    """Сырая вакансия — вход разбора. Имена = колонки raw_vacancies."""

    id: int
    raw_text: str
    hash: str


_RAW_SQL = "SELECT id, raw_text, hash FROM raw_vacancies ORDER BY id"


def load_raw(conn: psycopg.Connection[tuple[Any, ...]]) -> list[RawSource]:
    """Все сырые вакансии по порядку id — читаются один раз перед прогоном."""
    with conn.transaction():
        rows = conn.execute(_RAW_SQL).fetchall()
    return [RawSource(*row) for row in rows]
