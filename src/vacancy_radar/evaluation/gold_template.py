"""Шаблон эталона этапа 2: eval/gold_vacancies.yaml + тексты вакансий для разметки."""

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml

from vacancy_radar.db import connect

# Эталонная выборка: корзины, квоты и что проверяет каждая — в labeling-rules.md.
# Порядок важен: в нём вакансии попадут в шаблон.
GOLD_IDS: tuple[str, ...] = (
    "1000168291",
    "1000170174",
    "1000166519",
    "1000167775",
    "1000166280",
    "1000167600",
    "1000170641",
    "1000170640",
    "1000170275",
    "1000170270",
    "1000170236",
    "1000170231",
    "1000153847",
    "1000167594",
    "1000164629",
    "1000170262",
    "1000168310",
    "1000170166",
    "1000170702",
    "1000170224",
)

_SELECT_SQL = """
SELECT external_id, url, raw_text, hash
FROM raw_vacancies
WHERE source = 'habr' AND external_id = ANY(%s)
"""


@dataclass(frozen=True, slots=True)
class GoldSource:
    """Вакансия эталона в том виде, в каком она лежит в raw_vacancies."""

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
) -> list[GoldSource]:
    """Вакансии по id в порядке ids. Хоть одной нет в базе — RuntimeError."""
    rows = conn.execute(_SELECT_SQL, (list(ids),)).fetchall()
    by_id = {row[0]: GoldSource(*row) for row in rows}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise RuntimeError(f"нет в raw_vacancies: {', '.join(missing)}")
    return [by_id[i] for i in ids]


def write_texts(sources: Sequence[GoldSource], texts_dir: Path) -> None:
    """Каждый raw_text — в свой файл <id>.txt, чтобы размечать с текстом рядом."""
    texts_dir.mkdir(parents=True, exist_ok=True)
    for source in sources:
        path = texts_dir / f"{source.external_id}.txt"
        path.write_text(source.raw_text + "\n", encoding="utf-8")


# Невидимые символы, которые встречаются в заголовках (1000153847): в шаблоне
# пишем их escape-последовательностью, чтобы при разметке они были видны.
_INVISIBLE = frozenset("\u00a0\u200b\u200c\u200d\u2060\ufeff")


def _yaml_str(value: str) -> str:
    """Строка в двойных кавычках YAML: «:», «#», кавычки внутри ничего не сломают."""
    # Строка JSON — корректная строка YAML в двойных кавычках.
    quoted = json.dumps(value, ensure_ascii=False)
    return "".join(f"\\u{ord(ch):04x}" if ch in _INVISIBLE else ch for ch in quoted)


_HEADER = """\
# Эталон этапа 2: ручная разметка 20 вакансий. Правила — labeling-rules.md.
# Тексты вакансий — eval/texts/<id>.txt.
#
# TODO — поле ещё не размечено; оценка не запустится, пока TODO остались.
# null — «в тексте этого нет» (это ответ, а не пропуск).
# id / url / hash — служебные поля, не размечаются. hash — от raw_text на момент
# выгрузки: если вакансия потом изменится, оценка это заметит.
"""

# Поля Vacancy в порядке модели (title заполнен заранее) + подсказки.
_LABEL_FIELDS: tuple[tuple[str, str], ...] = (
    ("company", ""),
    ("grade", "junior / middle / senior / lead / unknown"),
    ("stack", "[Python, PostgreSQL]; нет технологий — []"),
    ("salary_from", "целое число или null"),
    ("salary_to", "целое число или null"),
    ("currency", "RUB / USD / EUR или null"),
    ("work_format", "remote / hybrid / office / unknown"),
    ("location", '"Москва; Вологда" или null'),
)


def render_template(sources: Sequence[GoldSource]) -> str:
    """Текст шаблона eval/gold_vacancies.yaml: список вакансий, поля — TODO."""
    lines = [_HEADER]
    for source in sources:
        lines.append(f"- id: {_yaml_str(source.external_id)}")
        lines.append(f"  url: {_yaml_str(source.url)}")
        lines.append(f"  hash: {_yaml_str(source.hash)}")
        lines.append(f"  title: {_yaml_str(source.title)}")
        for field, hint in _LABEL_FIELDS:
            comment = f"  # {hint}" if hint else ""
            lines.append(f"  {field}: TODO{comment}")
        lines.append("")  # пустая строка между вакансиями
    return "\n".join(lines)


_GOLD_PATH = Path("eval/gold_vacancies.yaml")
_TEXTS_DIR = Path("eval/texts")


def _check_template(text: str, ids: Sequence[str]) -> None:
    """Шаблон читается обратно как YAML, id — те же и в том же порядке."""
    data = yaml.safe_load(text)
    read_ids = [entry["id"] for entry in data] if isinstance(data, list) else None
    if read_ids != list(ids):
        raise RuntimeError(f"шаблон читается не так, как задумано: {read_ids!r}")


def _parse_args(argv: Sequence[str] | None = None) -> bool:
    """Ключи командной строки; возвращает значение --force."""
    parser = argparse.ArgumentParser(
        prog="python -m vacancy_radar.evaluation.gold_template",
        description=f"Сгенерировать {_GOLD_PATH} и выгрузить тексты в {_TEXTS_DIR}/.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help=f"перезаписать существующий {_GOLD_PATH} (разметка пропадёт!)",
    )
    force: bool = parser.parse_args(argv).force
    return force


def main(argv: Sequence[str] | None = None) -> None:
    force = _parse_args(argv)
    if _GOLD_PATH.exists() and not force:
        raise SystemExit(
            f"{_GOLD_PATH} уже есть — в нём может быть разметка. Перезаписать: --force"
        )

    with connect() as conn:
        sources = load_sources(conn, GOLD_IDS)

    text = render_template(sources)
    _check_template(text, GOLD_IDS)  # до записи: битый шаблон на диск не попадёт

    write_texts(sources, _TEXTS_DIR)
    _GOLD_PATH.write_text(text, encoding="utf-8")
    print(f"Тексты: {len(sources)} файлов в {_TEXTS_DIR}/")
    print(f"Шаблон: {_GOLD_PATH}")


if __name__ == "__main__":
    main()
