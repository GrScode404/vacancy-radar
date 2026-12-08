"""Вакансии из raw_vacancies для оценки: эталон и отладочный набор."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

_SELECT_SQL = """
SELECT external_id, url, raw_text, hash
FROM raw_vacancies
WHERE source = 'habr' AND external_id = ANY(%s)
"""


@dataclass(frozen=True, slots=True)
class Source:
    """Вакансия в том виде, в каком она лежит в raw_vacancies."""

    external_id: str
    url: str
    raw_text: str
    hash: str

    @property
    def title(self) -> str:
        """Правило разметки: title — дословно первая строка raw_text."""
        return self.raw_text.split("\n", 1)[0]


def load_sources(
    conn: psycopg.Connection[tuple[Any, ...]], ids: Sequence[str]
) -> list[Source]:
    """Вакансии по id в порядке ids. Хоть одной нет в базе — RuntimeError."""
    rows = conn.execute(_SELECT_SQL, (list(ids),)).fetchall()
    by_id = {row[0]: Source(*row) for row in rows}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise RuntimeError(f"нет в raw_vacancies: {', '.join(missing)}")
    return [by_id[i] for i in ids]


def write_texts(sources: Sequence[Source], texts_dir: Path) -> None:
    """Каждый raw_text — в свой файл <id>.txt, чтобы сверять ответы с текстом."""
    texts_dir.mkdir(parents=True, exist_ok=True)
    for source in sources:
        path = texts_dir / f"{source.external_id}.txt"
        path.write_text(source.raw_text + "\n", encoding="utf-8")
