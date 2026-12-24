"""Чанки группы → документы LangChain и отпечаток (этап 3).

Чистые функции: без базы и без модели.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, fields
from datetime import date

from langchain_core.documents import Document

from vacancy_radar.indexing.chunks import Chunk
from vacancy_radar.indexing.groups import Group

# Ключи metadata = колонки таблиц чанков; этот же список получит PGVectorStore
METADATA_COLUMNS = [*(f.name for f in fields(Group)), "section", "chunk_index"]


def to_documents(group: Group, chunks: Sequence[Chunk]) -> list[Document]:
    """Документ на чанк: текст + поля группы (М1) + раздел и номер."""
    return [
        Document(
            id=f"{group.group_key}:{chunk.chunk_index}",
            page_content=chunk.content,
            metadata={
                **asdict(group),
                "section": chunk.section,
                "chunk_index": chunk.chunk_index,
            },
        )
        for chunk in chunks
    ]


def fingerprint(documents: Sequence[Document], model: str) -> str:
    """sha256 всего, что попадёт в индекс: модель, id, тексты, метаданные."""
    payload = [model, [[d.id, d.page_content, d.metadata] for d in documents]]
    # default вызывается для того, чего нет в JSON; у нас это только даты,
    # на любом другом типе date.isoformat упадёт с TypeError
    text = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, default=date.isoformat
    )
    return hashlib.sha256(text.encode()).hexdigest()
