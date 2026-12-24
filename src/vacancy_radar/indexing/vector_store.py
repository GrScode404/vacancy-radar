"""Подключение PGVectorStore к таблицам чанков (этап 3)."""

from typing import Literal

from langchain_ollama import OllamaEmbeddings
from langchain_postgres import PGEngine, PGVectorStore

from vacancy_radar.indexing.documents import METADATA_COLUMNS

IndexName = Literal["whole", "sections"]

# Таблица на вариант индекса (Т2)
_TABLES: dict[IndexName, str] = {
    "whole": "chunks_whole",
    "sections": "chunks_sections",
}

# Производная bge-m3 с окном 8192 токена: ollama/bge-m3-8k.Modelfile.
# Имя входит в отпечаток: новые настройки модели — новое имя.
EMBEDDING_MODEL = "bge-m3-8k"


def open_store(engine: PGEngine, index_name: IndexName) -> PGVectorStore:
    """Хранилище поверх готовой таблицы. Нет нужной колонки — ValueError."""
    return PGVectorStore.create_sync(
        engine=engine,
        embedding_service=OllamaEmbeddings(model=EMBEDDING_MODEL),
        table_name=_TABLES[index_name],
        id_column="id",
        content_column="content",
        embedding_column="embedding",
        metadata_columns=METADATA_COLUMNS,
        metadata_json_column="metadata",
    )
