"""Индексация: raw_vacancies + vacancies → vacancy_groups (этап 3).

Пока только группы, без чанков. Одна транзакция на всё: группы либо обновились
целиком, либо остались прежними; модель не вызывается, прогон короткий.
"""

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable
from typing import Any

import psycopg

from vacancy_radar.db import connect
from vacancy_radar.indexing.body import group_key, split_raw_text
from vacancy_radar.indexing.groups import Group, Member, fold
from vacancy_radar.indexing.store import (
    count_not_ready,
    delete_missing,
    load_members,
    upsert_group,
)
from vacancy_radar.log_config import setup_logging

logger = logging.getLogger(__spec__.name)  # при python -m __name__ == "__main__"


def _build_groups(members: Iterable[tuple[str, Member]]) -> list[Group]:
    """Разложить копии по ключу группы и свернуть каждую группу."""
    by_key: defaultdict[str, list[Member]] = defaultdict(list)
    for raw_text, member in members:
        by_key[group_key(split_raw_text(raw_text))].append(member)
    return [fold(key, copies) for key, copies in by_key.items()]


def _sync_groups(conn: psycopg.Connection[tuple[Any, ...]]) -> None:
    """Привести vacancy_groups в соответствие с raw_vacancies + vacancies."""
    counts: Counter[str] = Counter()
    with conn.transaction():
        members = load_members(conn)
        not_ready = count_not_ready(conn)
        groups = _build_groups(members)
        for group in groups:
            counts[upsert_group(conn, group)] += 1
        counts["deleted"] = delete_missing(conn, [g.group_key for g in groups])

    # Сводка — после выхода из блока: транзакция уже закоммичена
    if not_ready:
        logger.warning(
            "Пропущено %d вакансий без актуального разбора: запусти extraction.run",
            not_ready,
        )
    logger.info(
        "Вакансий %d → групп %d (из нескольких копий: %d)",
        len(members),
        len(groups),
        sum(len(g.raw_vacancy_ids) > 1 for g in groups),
    )
    logger.info(
        "Группы: inserted=%d updated=%d unchanged=%d deleted=%d",
        counts["inserted"],
        counts["updated"],
        counts["unchanged"],
        counts["deleted"],
    )


def main() -> None:
    setup_logging()
    with connect() as conn:
        _sync_groups(conn)


if __name__ == "__main__":
    main()
