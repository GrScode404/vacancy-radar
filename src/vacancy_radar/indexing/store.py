"""Чтение копий и запись групп в vacancy_groups (этап 3).

Функции не открывают транзакцию сами: всё обновление групп — одна транзакция,
её границы задаёт run.py.
"""

from collections.abc import Collection
from dataclasses import asdict, fields
from typing import Any, Literal

import psycopg

from vacancy_radar.indexing.groups import Group, Member
from vacancy_radar.indexing.vector_store import IndexName

UpsertResult = Literal["inserted", "updated", "unchanged"]

# Поля Member из raw_vacancies; остальные — одноимённые колонки vacancies
_RAW_COLUMNS = {
    "raw_vacancy_id": "r.id",
    "url": "r.url",
    "published_at": "r.published_at",
}
_MEMBER_COLUMNS = [_RAW_COLUMNS.get(f.name, f"v.{f.name}") for f in fields(Member)]

# raw_hash = hash: поля разобраны по текущему тексту, а не по прежнему
_MEMBERS_SQL = f"""
SELECT r.raw_text, {", ".join(_MEMBER_COLUMNS)}
FROM raw_vacancies r
JOIN vacancies v ON v.raw_vacancy_id = r.id AND v.raw_hash = r.hash
ORDER BY r.id
"""


def load_members(
    conn: psycopg.Connection[tuple[Any, ...]],
) -> list[tuple[str, Member]]:
    """Пары (raw_text, копия) для всех вакансий с актуальным разбором."""
    rows = conn.execute(_MEMBERS_SQL).fetchall()
    return [(raw_text, Member(*values)) for raw_text, *values in rows]


_NOT_READY_SQL = """
SELECT count(*)
FROM raw_vacancies r
LEFT JOIN vacancies v ON v.raw_vacancy_id = r.id AND v.raw_hash = r.hash
WHERE v.raw_vacancy_id IS NULL
"""


def count_not_ready(conn: psycopg.Connection[tuple[Any, ...]]) -> int:
    """Сколько вакансий не разобрано или разобрано по прежнему тексту."""
    row = conn.execute(_NOT_READY_SQL).fetchone()
    assert row is not None  # count(*) всегда возвращает строку
    return int(row[0])


_COLUMNS = [f.name for f in fields(Group)]
_VALUE_COLUMNS = [c for c in _COLUMNS if c != "group_key"]

_UPSERT_SQL = f"""
INSERT INTO vacancy_groups ({", ".join(_COLUMNS)})
VALUES ({", ".join(f"%({c})s" for c in _COLUMNS)})
ON CONFLICT (group_key) DO UPDATE
SET {", ".join(f"{c} = EXCLUDED.{c}" for c in _VALUE_COLUMNS)}
WHERE ({", ".join(f"vacancy_groups.{c}" for c in _VALUE_COLUMNS)})
    IS DISTINCT FROM ({", ".join(f"EXCLUDED.{c}" for c in _VALUE_COLUMNS)})
RETURNING (xmax = 0) AS inserted
"""


def upsert_group(
    conn: psycopg.Connection[tuple[Any, ...]], group: Group
) -> UpsertResult:
    """Вставить группу или обновить её поля. Что произошло — в результате."""
    row = conn.execute(_UPSERT_SQL, asdict(group)).fetchone()
    if row is None:
        return "unchanged"
    return "inserted" if row[0] else "updated"


_DELETE_SQL = "DELETE FROM vacancy_groups WHERE group_key <> ALL(%s)"


def delete_missing(
    conn: psycopg.Connection[tuple[Any, ...]], keys: Collection[str]
) -> int:
    """Удалить группы не из keys (каскадом — их чанки и отпечатки)."""
    if not keys:
        # <> ALL('{}') истинно для любой строки: удалился бы весь индекс
        raise ValueError("пустой список групп: удаление стёрло бы весь индекс")
    return conn.execute(_DELETE_SQL, [list(keys)]).rowcount


def load_html(
    conn: psycopg.Connection[tuple[Any, ...]], ids: Collection[int]
) -> dict[int, str]:
    """HTML описания по raw_vacancies.id — исходник для нарезки на разделы."""
    rows = conn.execute(
        "SELECT id, raw_json->>'description' FROM raw_vacancies WHERE id = ANY(%s)",
        [list(ids)],
    ).fetchall()
    return dict(rows)


def load_fingerprints(
    conn: psycopg.Connection[tuple[Any, ...]], index_name: IndexName
) -> dict[str, str]:
    """group_key → отпечаток для групп, записанных в этот индекс полностью."""
    rows = conn.execute(
        "SELECT group_key, fingerprint FROM index_state WHERE index_name = %s",
        [index_name],
    ).fetchall()
    return dict(rows)


def delete_fingerprint(
    conn: psycopg.Connection[tuple[Any, ...]], index_name: IndexName, group_key: str
) -> None:
    """Снять отметку «готово» — до того, как трогать чанки группы."""
    conn.execute(
        "DELETE FROM index_state WHERE index_name = %s AND group_key = %s",
        [index_name, group_key],
    )


def save_fingerprint(
    conn: psycopg.Connection[tuple[Any, ...]],
    index_name: IndexName,
    group_key: str,
    fingerprint: str,
) -> None:
    """Поставить отметку «готово» — после записи всех чанков группы.

    Без ON CONFLICT: старая отметка должна быть уже снята, иначе — ошибка.
    """
    conn.execute(
        "INSERT INTO index_state (index_name, group_key, fingerprint) "
        "VALUES (%s, %s, %s)",
        [index_name, group_key, fingerprint],
    )
