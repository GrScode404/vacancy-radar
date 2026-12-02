"""Конвейер: страница вакансии (URL + HTML) → RawVacancy."""

import logging

from vacancy_radar.scraper.extract import (
    build_raw_text,
    external_id_from_url,
    extract_job_posting,
    posting_date,
    posting_identifier,
)
from vacancy_radar.scraper.store import RawVacancy

logger = logging.getLogger(__name__)

SOURCE = "habr"
_CANONICAL_URL = "https://career.habr.com/vacancies/{}"


def parse_vacancy(url: str, html: str) -> RawVacancy | None:
    """Страница вакансии → RawVacancy. None — пропустить (причина в логе)."""
    external_id = external_id_from_url(url)
    if external_id is None:
        logger.warning("Пропуск, URL не похож на вакансию: %s", url)
        return None

    posting = extract_job_posting(html)
    if posting is None:
        logger.warning("Пропуск, нет JSON-LD JobPosting: %s", url)
        return None

    raw_text = build_raw_text(posting)
    if raw_text is None:
        logger.warning("Пропуск, нет должности или описания: %s", url)
        return None

    identifier = posting_identifier(posting)
    if identifier is not None and identifier != external_id:
        logger.warning(
            "identifier.value %r не совпадает с id из URL %s: %s",
            identifier,
            external_id,
            url,
        )

    return RawVacancy.create(
        source=SOURCE,
        external_id=external_id,
        url=_CANONICAL_URL.format(external_id),
        published_at=posting_date(posting),
        raw_text=raw_text,
        raw_json=posting,
    )
