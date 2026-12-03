"""Кеш HTML-страниц вакансий на диске.

Запись в кеше — пара файлов: `<external_id>.html` (байты ответа как есть)
и `<external_id>.json` (метаданные). Нет любого из двух — записи нет.
Модуль работает только с файловой системой; скачивание — снаружи.
"""

import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

logger = logging.getLogger(__name__)

FORMAT_VERSION = 1


def _parse_aware(value: str) -> datetime:
    """ISO-строка → datetime с часовым поясом; без пояса — ValueError."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"дата без часового пояса: {value!r}")
    return parsed


@dataclass(frozen=True, slots=True)
class CacheMeta:
    """Метаданные записи кеша: с каким lastmod карты и когда скачали."""

    lastmod: datetime | None
    fetched_at: datetime

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "version": FORMAT_VERSION,
            "lastmod": self.lastmod.isoformat() if self.lastmod else None,
            "fetched_at": self.fetched_at.isoformat(),
        }

    @classmethod
    def from_json_dict(cls, data: object) -> Self:
        """Словарь из json.load → CacheMeta; что-то не так — ValueError."""
        if not isinstance(data, dict):
            raise ValueError(f"ожидался объект JSON, получен {type(data).__name__}")
        if data.get("version") != FORMAT_VERSION:
            raise ValueError(
                f"версия формата {data.get('version')!r}, ожидается {FORMAT_VERSION}"
            )
        lastmod = data.get("lastmod")
        fetched_at = data.get("fetched_at")
        if not (lastmod is None or isinstance(lastmod, str)):
            raise ValueError(
                f"lastmod: ожидалась строка или null, получено {lastmod!r}"
            )
        if not isinstance(fetched_at, str):
            raise ValueError(f"fetched_at: ожидалась строка, получено {fetched_at!r}")
        return cls(
            lastmod=_parse_aware(lastmod) if lastmod is not None else None,
            fetched_at=_parse_aware(fetched_at),
        )


@dataclass(frozen=True, slots=True)
class CacheEntry:
    """Запись кеша целиком: метаданные и HTML (байты как есть)."""

    meta: CacheMeta
    html: bytes


def _paths(cache_dir: Path, external_id: str) -> tuple[Path, Path]:
    """Пути к паре файлов записи: (.html, .json).

    external_id — только ASCII-цифры (см. external_id_from_url),
    поэтому безопасен как имя файла.
    """
    return cache_dir / f"{external_id}.html", cache_dir / f"{external_id}.json"


def _write_atomic(path: Path, data: bytes) -> None:
    """Атомарно записать файл: временный рядом, fsync, os.replace()."""
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def needs_fetch(
    meta: CacheMeta | None, lastmod: datetime | None, *, refresh: bool
) -> bool:
    """Нужно ли скачать страницу заново.

    meta — метаданные из кеша (None = записи нет), lastmod — из карты сайта.
    """
    if refresh or meta is None:
        return True
    if lastmod is None:
        return False
    return meta.lastmod != lastmod


def read_entry(cache_dir: Path, external_id: str) -> CacheEntry | None:
    """Прочитать запись кеша; None — записи нет или она испорчена.

    Нет записи — debug; испорченные метаданные или нет HTML — warning с путём.
    Прочие ошибки файловой системы (нет прав и т.п.) пробрасываются.
    """
    html_path, json_path = _paths(cache_dir, external_id)

    try:
        raw_meta = json_path.read_bytes()
    except FileNotFoundError:
        logger.debug("Кеш: записи нет: %s", json_path)
        return None

    try:
        meta = CacheMeta.from_json_dict(json.loads(raw_meta))
    except ValueError as exc:
        logger.warning("Кеш: испорчены метаданные %s: %s", json_path, exc)
        return None

    try:
        html = html_path.read_bytes()
    except FileNotFoundError:
        logger.warning("Кеш: есть метаданные, но нет HTML: %s", html_path)
        return None

    return CacheEntry(meta=meta, html=html)


def write_entry(
    cache_dir: Path, external_id: str, html: bytes, lastmod: datetime | None
) -> CacheEntry:
    """Сохранить страницу в кеш: сначала HTML, потом .json.

    .json появляется только при целом HTML — так пара файлов
    всегда означает целую запись.
    """
    if lastmod is not None and lastmod.tzinfo is None:
        raise ValueError(f"lastmod без часового пояса: {lastmod!r}")
    html_path, json_path = _paths(cache_dir, external_id)
    meta = CacheMeta(lastmod=lastmod, fetched_at=datetime.now(UTC))
    cache_dir.mkdir(parents=True, exist_ok=True)
    _write_atomic(html_path, html)
    text = json.dumps(meta.to_json_dict(), indent=2) + "\n"
    _write_atomic(json_path, text.encode())
    return CacheEntry(meta=meta, html=html)
