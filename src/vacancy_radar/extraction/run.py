"""Полный прогон разбора: raw_vacancies → LLM → vacancies (этап 2, шаг 6).

Коммит на вакансию: обрыв (Ctrl+C, закрытое окно) стоит одной вакансии,
повторный запуск продолжит с места обрыва — уже разобранные этой же версией
(модель, промпт, reasoning, текст) пропускаются.
"""

import argparse
import logging
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import psycopg

from vacancy_radar.db import connect
from vacancy_radar.extraction.assemble import build_row
from vacancy_radar.extraction.llm import (
    MAX_OUTPUT_TOKENS,
    MODEL_NAME,
    REASONING,
    extract,
    make_extractor,
)
from vacancy_radar.extraction.prompt import PROMPT_SHA256
from vacancy_radar.extraction.store import done_ids, load_raw, upsert_vacancy
from vacancy_radar.log_config import setup_logging

logger = logging.getLogger(__spec__.name)  # при python -m __name__ == "__main__"


@dataclass(frozen=True, slots=True)
class _Args:
    limit: int | None
    retry_errors: bool


def _positive(value: str) -> int:
    """Тип для --limit: целое > 0 (0 и отрицательные — ошибка argparse)."""
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("ожидается целое больше 0")
    return n


def _parse_args(argv: Sequence[str] | None = None) -> _Args:
    parser = argparse.ArgumentParser(
        prog="python -m vacancy_radar.extraction.run",
        description="Разобрать вакансии из raw_vacancies моделью → vacancies",
    )
    parser.add_argument(
        "--limit",
        type=_positive,
        help="сколько вакансий отправить модели (пропущенные не считаются)",
    )
    parser.add_argument(
        "--retry-errors",
        action="store_true",
        help="заново разобрать вакансии, у которых в прошлый раз была ошибка",
    )
    args = parser.parse_args(argv)
    return _Args(limit=args.limit, retry_errors=args.retry_errors)


def _run(
    conn: psycopg.Connection[tuple[Any, ...]],
    counts: Counter[str],
    *,
    limit: int | None,
    retry_errors: bool,
) -> None:
    """Разобрать неразобранные вакансии; счётчики — в counts (для сводки)."""
    done = done_ids(
        conn,
        model=MODEL_NAME,
        prompt_sha256=PROMPT_SHA256,
        reasoning=REASONING,
        retry_errors=retry_errors,
    )
    sources = load_raw(conn)
    todo = [s for s in sources if s.id not in done]
    counts["skipped"] = len(sources) - len(todo)
    if limit is not None:
        todo = todo[:limit]
    logger.info(
        "Вакансий: всего %d, пропущено %d, к разбору %d",
        len(sources),
        counts["skipped"],
        len(todo),
    )

    extractor = make_extractor(MODEL_NAME, reasoning=REASONING)
    for n, source in enumerate(todo, start=1):
        start = time.perf_counter()
        extraction = extract(extractor, source.raw_text)
        seconds = round(time.perf_counter() - start, 1)
        row = build_row(
            source.id,
            source.raw_text,
            source.hash,
            extraction,
            model=MODEL_NAME,
            prompt_sha256=PROMPT_SHA256,
            reasoning=REASONING,
            seconds=seconds,
        )
        upsert_vacancy(conn, row)

        counts["parsed"] += 1
        if row.error is not None:
            counts["errors"] += 1
        if extraction.output_tokens == MAX_OUTPUT_TOKENS:
            counts["hit_limit"] += 1
            logger.warning(
                "id=%d: упёрлась в предел %d токенов",
                source.id,
                MAX_OUTPUT_TOKENS,
            )
        logger.info(
            "%d/%d id=%d: %.1f с, токены %s → %s, ошибка: %s",
            n,
            len(todo),
            source.id,
            seconds,
            extraction.input_tokens,
            extraction.output_tokens,
            "да" if row.error is not None else "нет",
        )


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    setup_logging()
    counts: Counter[str] = Counter()
    try:
        with connect() as conn:
            _run(conn, counts, limit=args.limit, retry_errors=args.retry_errors)
    except KeyboardInterrupt:
        logger.warning("Прервано (Ctrl+C) — повторный запуск продолжит с места обрыва")
        raise SystemExit(130) from None
    finally:
        logger.info(
            "Итог: разобрано %d (ошибок %d, упёрлись в предел %d), пропущено %d",
            counts["parsed"],
            counts["errors"],
            counts["hit_limit"],
            counts["skipped"],
        )


if __name__ == "__main__":
    main()
