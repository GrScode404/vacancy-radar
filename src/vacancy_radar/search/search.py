"""Поиск вакансий: фильтры → ближайшие чанки → лучший чанк группы → top групп."""

from dataclasses import dataclass
from typing import Any

import psycopg
from langchain_core.documents import Document
from langchain_postgres import PGVectorStore

from vacancy_radar.search.filters import SearchFilters, store_filter
from vacancy_radar.search.store import groups_by_stack

# Чанков берём с запасом: у вакансии их может быть несколько (индекс sections)
TOP_CHUNKS = 20
TOP_GROUPS = 5


@dataclass(frozen=True)
class Found:
    """Найденная вакансия (группа) и её ближайший к вопросу чанк."""

    group_key: str
    distance: float  # косинусное расстояние: 0 — одинаковые, меньше — ближе
    chunk: Document


def best_per_group(hits: list[tuple[Document, float]], limit: int) -> list[Found]:
    """Первый чанк каждой группы, не больше limit групп.

    hits отсортированы по расстоянию, поэтому первый чанк группы — ближайший.
    """
    best: dict[str, Found] = {}
    for chunk, distance in hits:
        key = chunk.metadata["group_key"]
        if key not in best:
            best[key] = Found(group_key=key, distance=distance, chunk=chunk)
    return list(best.values())[:limit]


def search(
    conn: psycopg.Connection[tuple[Any, ...]],
    store: PGVectorStore,
    question: str,
    filters: SearchFilters,
) -> list[Found]:
    """До TOP_GROUPS вакансий, ближайшие первыми; ничего не подошло — [].

    Индекс (whole / sections) определяет store: см. open_store.
    """
    group_keys = None
    if filters.stack is not None:
        group_keys = groups_by_stack(conn, filters.stack)
        if not group_keys:
            return []  # под фильтр не подошла ни одна группа, искать негде
    hits = store.similarity_search_with_score(
        question, k=TOP_CHUNKS, filter=store_filter(filters, group_keys)
    )
    return best_per_group(hits, TOP_GROUPS)
