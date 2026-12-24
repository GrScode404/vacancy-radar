"""Предфильтр по stack: PGVectorStore не умеет фильтровать по массивам."""

from typing import Any

import psycopg

# lower с обеих сторон: normalize_stack регистр не выравнивает.
# @> — «содержит все»; stack IS NULL даёт пустой массив и не проходит.
_BY_STACK_SQL = """
SELECT group_key
FROM vacancy_groups
WHERE ARRAY(SELECT lower(x) FROM unnest(stack) AS x)
   @> ARRAY(SELECT lower(x) FROM unnest(%s::text[]) AS x)
ORDER BY group_key
"""


def groups_by_stack(
    conn: psycopg.Connection[tuple[Any, ...]], stack: list[str]
) -> list[str]:
    """Ключи групп, у которых в stack есть все технологии из списка."""
    if not stack:
        # @> '{}' истинно для любой строки: фильтр пропустил бы всю базу
        raise ValueError("пустой stack: фильтр пропустил бы все группы")
    return [key for (key,) in conn.execute(_BY_STACK_SQL, [stack])]
