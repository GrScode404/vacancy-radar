"""Оценка прогонов на эталоне: eval/gold/runs/<label>.json против разметки.

Запуск: uv run --env-file .env python -m vacancy_radar.evaluation.evaluate v5r v6
"""

import argparse
import json
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any, get_args

import yaml
from pydantic import ValidationError

from vacancy_radar.db import connect
from vacancy_radar.evaluation.gold_template import GOLD_IDS
from vacancy_radar.evaluation.metrics import (
    PARSE_ERROR,
    FieldScore,
    Pair,
    SalaryScore,
    StackScore,
    confusion,
    exact_score,
    norm_location,
    norm_text,
    salary_score,
    stack_score,
)
from vacancy_radar.evaluation.sources import Source, load_sources
from vacancy_radar.extraction.assemble import Fields, assemble_fields
from vacancy_radar.extraction.normalize import normalize_stack
from vacancy_radar.extraction.schema import Vacancy

GOLD_PATH = Path("eval/gold_vacancies.yaml")
RUNS_DIR = Path("eval/gold/runs")
REPORTS_DIR = Path("eval/gold/reports")
_SERVICE_FIELDS = frozenset({"id", "url", "hash"})
_TODO = "TODO"


@dataclass(frozen=True, slots=True)
class GoldItem:
    """Размеченная вакансия: разметка + hash текста на момент выгрузки."""

    id: str
    hash: str
    vacancy: Vacancy


def _todo_fields(item: dict[str, Any]) -> list[str]:
    """Поля, где осталось TODO — значением или элементом списка (stack)."""
    return [
        key
        for key, value in item.items()
        if value == _TODO or (isinstance(value, list) and _TODO in value)
    ]


def load_gold(path: Path = GOLD_PATH) -> list[GoldItem]:
    """Эталон после всех проверок; что-то не так — SystemExit с причиной."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if tuple(item["id"] for item in data) != GOLD_IDS:
        raise SystemExit(f"id в {path} не совпадают с GOLD_IDS (состав или порядок)")

    todos = [
        f"{item['id']}: {', '.join(todo)}"
        for item in data
        if (todo := _todo_fields(item))
    ]
    if todos:
        raise SystemExit("в эталоне остались TODO:\n" + "\n".join(todos))

    items: list[GoldItem] = []
    problems: list[str] = []
    for item in data:
        fields = {k: v for k, v in item.items() if k not in _SERVICE_FIELDS}
        try:
            vacancy = Vacancy.model_validate(fields, strict=True)
        except ValidationError as e:
            problems.append(f"{item['id']}: {e}")
            continue
        items.append(GoldItem(item["id"], item["hash"], vacancy))
    if problems:
        raise SystemExit("разметка не проходит Vacancy:\n" + "\n".join(problems))
    changed = [
        f"{g.id}: {g.vacancy.stack} → {normalized}"
        for g in items
        if (normalized := normalize_stack(g.vacancy.stack)) != g.vacancy.stack
    ]
    if changed:
        raise SystemExit("normalize_stack меняет эталон:\n" + "\n".join(changed))
    return items


@dataclass(frozen=True, slots=True)
class RunResult:
    vacancy: Vacancy | None  # None — ошибка разбора
    output_tokens: int | None
    error: str | None


@dataclass(frozen=True, slots=True)
class Run:
    label: str
    prompt_sha256: str
    num_predict: int
    results: dict[str, RunResult]  # id → результат

    @property
    def hit_limit(self) -> list[str]:
        """id вакансий, упёршихся в предел выходных токенов."""
        return [
            vacancy_id
            for vacancy_id, r in self.results.items()
            if r.output_tokens == self.num_predict
        ]


def _parse_vacancy(value: dict[str, Any] | None) -> Vacancy | None:
    return None if value is None else Vacancy.model_validate(value)


def load_run(label: str) -> Run:
    """Прогон эталона по метке; не gold или другой состав id — SystemExit."""
    path = RUNS_DIR / f"{label}.json"
    if not path.exists():
        raise SystemExit(f"нет прогона {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["set"] != "gold":
        raise SystemExit(f"{path}: набор {data['set']!r}, а не gold")
    if sorted(r["id"] for r in data["results"]) != sorted(GOLD_IDS):
        raise SystemExit(f"{path}: id не совпадают с эталоном")
    results = {
        r["id"]: RunResult(_parse_vacancy(r["vacancy"]), r["output_tokens"], r["error"])
        for r in data["results"]
    }
    return Run(data["label"], data["prompt_sha256"], data["num_predict"], results)


def changed_texts(gold: Sequence[GoldItem], sources: Sequence[Source]) -> list[str]:
    """id вакансий, чей текст в базе изменился после разметки."""
    return [g.id for g, s in zip(gold, sources, strict=True) if g.hash != s.hash]


# Поля с точным совпадением — в порядке критерия выбора: work_format, потом остальные.
_EXACT_KEYS: dict[str, Callable[[Vacancy], object]] = {
    "work_format": lambda v: v.work_format,
    "grade": lambda v: v.grade,
    "location": lambda v: norm_location(v.location),
    "title": lambda v: norm_text(v.title),
    "company": lambda v: norm_text(v.company),
}
_CONFUSION_KEYS: dict[str, Callable[[Vacancy], str]] = {
    "work_format": lambda v: v.work_format,
    "grade": lambda v: v.grade,
}

# Режимы нормализации stack в ответе модели; главный — MAIN_STACK_MODE.
_STACK_MODES: dict[str, Callable[[list[str]], list[str]] | None] = {
    "без нормализации": None,
    "словарь": partial(normalize_stack, context_1c=False),
    "словарь + 1С": normalize_stack,
}
MAIN_STACK_MODE = "словарь + 1С"


def make_pairs(gold: Sequence[GoldItem], run: Run) -> list[Pair]:
    """Эталон и ответы прогона — парами по id."""
    return [Pair(g.id, g.vacancy, run.results[g.id].vacancy) for g in gold]


def _fields_to_vacancy(fields: Fields) -> Vacancy:
    """Строка итоговой таблицы → Vacancy, чтобы мерить её теми же метриками.

    Только для вакансий с ответом модели: при ошибке разбора у Fields нет
    grade и stack, и Vacancy не соберётся — такую вакансию не переводим.
    """
    return Vacancy.model_validate(
        {
            "title": fields.title,
            "company": fields.company,
            "grade": fields.grade,
            "stack": fields.stack,
            "salary_from": fields.salary_from,
            "salary_to": fields.salary_to,
            "currency": fields.currency,
            "work_format": fields.work_format,
            "location": "; ".join(fields.location) if fields.location else None,
        }
    )


def table_run(run: Run, raw_texts: Mapping[str, str]) -> Run:
    """Прогон «итоговая таблица»: ответы run, собранные как в vacancies (вариант C).

    raw_texts — id → raw_text. Ошибка разбора остаётся ошибкой (vacancy = None):
    промах по всем полям, как у самого прогона (решение 1b).
    """
    results = {
        vacancy_id: replace(
            r,
            vacancy=(
                None
                if r.vacancy is None
                else _fields_to_vacancy(
                    assemble_fields(raw_texts[vacancy_id], r.vacancy)
                )
            ),
        )
        for vacancy_id, r in run.results.items()
    }
    return replace(run, label=f"{run.label} · таблица", results=results)


@dataclass(frozen=True, slots=True)
class Scores:
    """Все метрики одного прогона."""

    run: Run
    errors: int
    stack: dict[str, StackScore]  # режим нормализации → метрики
    salary: SalaryScore
    exact: dict[str, FieldScore]
    confusions: dict[str, Counter[tuple[str, str]]]


def score_run(gold: Sequence[GoldItem], run: Run) -> Scores:
    pairs = make_pairs(gold, run)
    return Scores(
        run=run,
        errors=sum(p.pred is None for p in pairs),
        stack={mode: stack_score(pairs, f) for mode, f in _STACK_MODES.items()},
        salary=salary_score(pairs),
        exact={name: exact_score(pairs, key) for name, key in _EXACT_KEYS.items()},
        confusions={
            name: confusion(pairs, key) for name, key in _CONFUSION_KEYS.items()
        },
    )


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Таблица Markdown; | внутри ячейки экранируется."""

    def line(cells: Sequence[str]) -> str:
        return "| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |"

    return "\n".join([line(header), "|" + "---|" * len(header), *map(line, rows)])


def _fmt(value: object) -> str:
    """Значение поля для отчёта: null, множества — по алфавиту, тройка — через /."""
    if value is None:
        return "null"
    if isinstance(value, set | frozenset):
        return "; ".join(sorted(value)) if value else "∅"
    if isinstance(value, tuple):
        return " / ".join(_fmt(v) for v in value)
    return str(value)


def _exact_row(
    field: str,
) -> tuple[Callable[["Scores"], str], Callable[["Scores"], float]]:
    """Ячейка и число для строки сводки по полю с точным совпадением."""
    return (
        lambda s: f"{s.exact[field].correct}/{s.exact[field].total}",
        lambda s: s.exact[field].correct,
    )


def _stack_row(
    mode: str,
) -> tuple[Callable[["Scores"], str], Callable[["Scores"], float]]:
    """Ячейка «F1 (P / R)» и число F1 для строки сводки по режиму stack."""

    def cell(s: Scores) -> str:
        st = s.stack[mode]
        return f"{st.f1:.3f} ({st.precision:.3f} / {st.recall:.3f})"

    return cell, lambda s: s.stack[mode].f1


def _counts(st: StackScore) -> str:
    return f"{st.tp} / {st.fp} / {st.fn}"


def _empty(st: StackScore) -> str:
    return f"{st.empty_correct}/{st.empty_total}"


def _summary(scores: Sequence[Scores]) -> str:
    """Сводная таблица версий — строки в порядке критерия выбора."""
    with_delta = len(scores) == 2
    rows: list[list[str]] = []

    def add(
        name: str,
        cell: Callable[[Scores], str],
        number: Callable[[Scores], float] | None = None,
        delta_fmt: str = "{:+.0f}",
    ) -> None:
        row = [name, *(cell(s) for s in scores)]
        if with_delta:
            delta = number(scores[1]) - number(scores[0]) if number else None
            row.append("" if delta is None else delta_fmt.format(delta))
        rows.append(row)

    add("prompt_sha256", lambda s: s.run.prompt_sha256)
    add(
        "Ошибки разбора",
        lambda s: f"{s.errors}/{len(s.run.results)}",
        lambda s: s.errors,
    )
    add("Упёрлись в предел", lambda s: ", ".join(s.run.hit_limit) or "—")
    for mode in _STACK_MODES:
        name = f"stack F1 (P / R) — {mode}"
        add(
            f"**{name}**" if mode == MAIN_STACK_MODE else name,
            *_stack_row(mode),
            "{:+.3f}",
        )
    add("stack TP / FP / FN", lambda s: _counts(s.stack[MAIN_STACK_MODE]))
    add("stack: [] верно", lambda s: _empty(s.stack[MAIN_STACK_MODE]))
    add(
        "**salary** (тройка)",
        lambda s: f"{s.salary.triple.correct}/{s.salary.triple.total}",
        lambda s: s.salary.triple.correct,
    )
    add(
        "salary: ложная / пропущенная / неверная",
        lambda s: f"{s.salary.false} / {s.salary.missed} / {s.salary.wrong}",
    )
    for field in _EXACT_KEYS:
        add(f"**{field}**" if field == "work_format" else field, *_exact_row(field))

    header = ["Метрика", *(s.run.label for s in scores)]
    if with_delta:
        header.append(f"Δ {scores[1].run.label} − {scores[0].run.label}")
    return _table(header, rows)


def _confusion_table(counts: Counter[tuple[str, str]], field: str) -> str:
    """Строки — эталон, столбцы — ответ модели; варианты — из схемы."""
    labels = list(get_args(Vacancy.model_fields[field].annotation))
    rows = [
        [g, *(str(counts[(g, p)] or "·") for p in [*labels, PARSE_ERROR])]
        for g in labels
    ]
    return _table(["эталон \\ ответ", *labels, "ошибка"], rows)


def _details(s: Scores) -> str:
    """Расхождения по полям одной версии — для разбора ошибок."""
    parts = [f"## {s.run.label}: расхождения"]
    lines: list[str] = []
    for d in s.stack[MAIN_STACK_MODE].diffs:
        if d.error:
            lines.append(f"- `{d.id}`: {PARSE_ERROR}")
        else:
            lines.append(
                f"- `{d.id}`: упущено: {_fmt(d.missed)}; лишнее: {_fmt(d.extra)}"
            )
    parts.append(f"### stack ({MAIN_STACK_MODE})\n\n" + ("\n".join(lines) or "нет"))

    fields = {"salary": s.salary.triple, **s.exact}
    for field, score in fields.items():
        lines = [
            f"- `{m.id}`: эталон {_fmt(m.gold)} → ответ {_fmt(m.pred)}"
            for m in score.mismatches
        ]
        parts.append(f"### {field}\n\n" + ("\n".join(lines) or "нет"))
        if field in s.confusions:
            parts.append(_confusion_table(s.confusions[field], field))
    return "\n\n".join(parts)


def render_report(scores: Sequence[Scores], changed: Sequence[str]) -> str:
    """Весь отчёт: сводка версий, потом расхождения каждой."""
    labels = ", ".join(s.run.label for s in scores)
    texts = (
        f"**Внимание:** после разметки изменился текст: {', '.join(changed)}"
        if changed
        else "Тексты вакансий в базе совпадают с размеченными (hash)."
    )
    parts = [
        f"# Оценка на эталоне: {labels}",
        f"Эталон: {GOLD_PATH} ({len(GOLD_IDS)} вакансий). {texts}",
        "stack: ответ модели нормализуется `normalize_stack` (три режима в сводке, "
        f"расхождения — для «{MAIN_STACK_MODE}»); эталон не нормализуется — "
        "проверено, что нормализация его не меняет.",
        _summary(scores),
        *(_details(s) for s in scores),
    ]
    return "\n\n".join(parts) + "\n"


@dataclass(frozen=True, slots=True)
class _Args:
    labels: list[str]
    table: bool


def _parse_args(argv: Sequence[str] | None = None) -> _Args:
    """Метки прогонов; повторы — ошибка; --table — только с одной меткой."""
    parser = argparse.ArgumentParser(
        prog="python -m vacancy_radar.evaluation.evaluate",
        description="Оценить прогоны эталона → eval/gold/reports/<метки>.md",
    )
    parser.add_argument("labels", nargs="+", help="метки прогонов: v5r v6")
    parser.add_argument(
        "--table",
        action="store_true",
        help="добавить столбец итоговой таблицы vacancies (вариант C) для метки",
    )
    ns = parser.parse_args(argv)
    labels: list[str] = ns.labels
    if len(set(labels)) != len(labels):
        parser.error("метки повторяются")
    if ns.table and len(labels) != 1:
        parser.error("--table — только с одной меткой (Δ = вклад кода)")
    return _Args(labels, ns.table)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    gold = load_gold()
    runs = [load_run(label) for label in args.labels]
    with connect() as conn:
        sources = load_sources(conn, [g.id for g in gold])
    changed = changed_texts(gold, sources)
    if args.table:
        raw_texts = {s.external_id: s.raw_text for s in sources}
        runs.append(table_run(runs[0], raw_texts))
    report = render_report([score_run(gold, run) for run in runs], changed)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    name = "_".join(args.labels) + ("_table" if args.table else "")
    path = REPORTS_DIR / f"{name}.md"
    path.write_text(report, encoding="utf-8")
    print(report)
    print(f"Отчёт: {path}")


if __name__ == "__main__":
    main()
