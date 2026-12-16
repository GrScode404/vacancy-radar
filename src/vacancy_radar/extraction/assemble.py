"""Сборка строки vacancies из шапки raw_text и ответа модели (вариант C, шаг 6)."""

from dataclasses import asdict, dataclass

from vacancy_radar.extraction.header import Header, parse_header
from vacancy_radar.extraction.llm import Extraction
from vacancy_radar.extraction.normalize import normalize_stack
from vacancy_radar.extraction.schema import Vacancy
from vacancy_radar.extraction.store import VacancyRow


@dataclass(frozen=True, slots=True)
class Fields:
    """Итоговые поля вакансии. Имена = колонки vacancies."""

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


def assemble_fields(raw_text: str, answer: Vacancy | None) -> Fields:
    """Вариант C: title, company, зарплата JSON-LD — из шапки; остальное — модель."""
    header = parse_header(raw_text)
    salary_from, salary_to, currency, salary_source = _salary(header, answer)
    return Fields(
        title=header.title,
        company=header.company,
        grade=answer.grade if answer is not None else None,
        stack=normalize_stack(answer.stack) if answer is not None else None,
        salary_from=salary_from,
        salary_to=salary_to,
        currency=currency,
        salary_source=salary_source,
        work_format=answer.work_format if answer is not None else None,
        location=_locations(answer.location) if answer is not None else None,
    )


def _salary(
    header: Header, answer: Vacancy | None
) -> tuple[int | None, int | None, str | None, str | None]:
    """(from, to, currency, source). Чисел нет нигде — всё None, валюта тоже."""
    if header.salary_from is not None or header.salary_to is not None:
        return header.salary_from, header.salary_to, header.currency, "json_ld"
    if answer is not None and (
        answer.salary_from is not None or answer.salary_to is not None
    ):
        return answer.salary_from, answer.salary_to, answer.currency, "llm"
    return None, None, None, None


def _locations(location: str | None) -> list[str] | None:
    """«Москва; Вологда» → ['Москва', 'Вологда']; пусто — None."""
    if location is None:
        return None
    cities = (c.strip() for c in location.split(";"))
    return list(dict.fromkeys(c for c in cities if c)) or None


def build_row(
    raw_vacancy_id: int,
    raw_text: str,
    raw_hash: str,
    extraction: Extraction,
    *,
    model: str,
    prompt_sha256: str,
    reasoning: bool,
    seconds: float,
) -> VacancyRow:
    """Строка vacancies: итоговые поля + сырой ответ, цена и версия."""
    answer = extraction.vacancy
    return VacancyRow(
        raw_vacancy_id=raw_vacancy_id,
        **asdict(assemble_fields(raw_text, answer)),
        llm_answer=answer.model_dump(mode="json") if answer is not None else None,
        error=repr(extraction.error) if extraction.error is not None else None,
        thinking=extraction.thinking,
        input_tokens=extraction.input_tokens,
        output_tokens=extraction.output_tokens,
        seconds=seconds,
        model=model,
        prompt_sha256=prompt_sha256,
        reasoning=reasoning,
        raw_hash=raw_hash,
    )
