"""Индексация: raw_vacancies + vacancies → группы → два индекса чанков (этап 3).

Группы обновляются одной транзакцией. Чанки — по группе: обрыв посередине
безопасен, следующий запуск продолжит с необработанных групп.
"""

import logging
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from typing import Any

import psycopg
from langchain_core.documents import Document
from langchain_postgres import PGEngine, PGVectorStore

from vacancy_radar.db import connect, sqlalchemy_url
from vacancy_radar.indexing.body import group_key, split_raw_text
from vacancy_radar.indexing.chunks import Chunk, chunk_sections, chunk_whole
from vacancy_radar.indexing.documents import fingerprint, to_documents
from vacancy_radar.indexing.groups import Group, Member, fold
from vacancy_radar.indexing.store import (
    count_not_ready,
    delete_fingerprint,
    delete_missing,
    load_fingerprints,
    load_html,
    load_members,
    save_fingerprint,
    upsert_group,
)
from vacancy_radar.indexing.vector_store import (
    EMBEDDING_MODEL,
    IndexName,
    open_store,
)
from vacancy_radar.log_config import setup_logging

logger = logging.getLogger(__spec__.name)  # при python -m __name__ == "__main__"


def _build_groups(members: Iterable[tuple[str, Member]]) -> list[Group]:
    """Разложить копии по ключу группы и свернуть каждую группу."""
    by_key: defaultdict[str, list[Member]] = defaultdict(list)
    for raw_text, member in members:
        by_key[group_key(split_raw_text(raw_text))].append(member)
    return [fold(key, copies) for key, copies in by_key.items()]


def _sync_groups(
    conn: psycopg.Connection[tuple[Any, ...]],
) -> tuple[list[Group], dict[int, str]]:
    """Привести vacancy_groups в соответствие с raw_vacancies + vacancies.

    Возвращает группы и тела вакансий по raw_vacancies.id — для нарезки.
    """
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

    return groups, {m.raw_vacancy_id: split_raw_text(raw).body for raw, m in members}


def _replace_chunks(
    conn: psycopg.Connection[tuple[Any, ...]],
    store: PGVectorStore,
    index_name: IndexName,
    group_key: str,
    documents: list[Document],
) -> None:
    """Заменить чанки группы. Отметка «готово» снимается первой, ставится последней."""
    with conn.transaction():
        delete_fingerprint(conn, index_name, group_key)
    store.delete(filter={"group_key": group_key})
    store.add_documents(documents)
    with conn.transaction():
        save_fingerprint(
            conn, index_name, group_key, fingerprint(documents, EMBEDDING_MODEL)
        )


def _sync_index(
    conn: psycopg.Connection[tuple[Any, ...]],
    store: PGVectorStore,
    index_name: IndexName,
    chunked: Sequence[tuple[Group, list[Chunk]]],
) -> None:
    """Обновить один индекс: только группы, у которых изменился отпечаток."""
    with conn.transaction():
        known = load_fingerprints(conn, index_name)
    counts: Counter[str] = Counter()
    try:
        for group, chunks in chunked:
            documents = to_documents(group, chunks)
            if known.get(group.group_key) == fingerprint(documents, EMBEDDING_MODEL):
                counts["unchanged"] += 1
                continue
            _replace_chunks(conn, store, index_name, group.group_key, documents)
            counts["indexed"] += 1
            counts["chunks"] += len(documents)
    finally:
        logger.info(
            "Индекс %s: indexed=%d unchanged=%d, записано чанков %d",
            index_name,
            counts["indexed"],
            counts["unchanged"],
            counts["chunks"],
        )


def main() -> None:
    setup_logging()
    with connect() as conn:
        groups, bodies = _sync_groups(conn)
        # Режем копию с наименьшим id: новая копия не меняет тексты чанков
        with conn.transaction():
            html = load_html(conn, [g.raw_vacancy_ids[0] for g in groups])
        # Нарезка целиком до записи: слишком длинный чанк упадёт здесь
        whole = [
            (g, chunk_whole(g.title, g.company, bodies[g.raw_vacancy_ids[0]]))
            for g in groups
        ]
        sections = [
            (g, chunk_sections(g.title, g.company, html[g.raw_vacancy_ids[0]]))
            for g in groups
        ]
        engine = PGEngine.from_connection_string(sqlalchemy_url())
        _sync_index(conn, open_store(engine, "whole"), "whole", whole)
        _sync_index(conn, open_store(engine, "sections"), "sections", sections)


if __name__ == "__main__":
    main()
