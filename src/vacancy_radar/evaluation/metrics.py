"""Метрики оценки разбора вакансий: чистые функции без файлов и базы."""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from vacancy_radar.extraction.schema import Vacancy

# Удаляются целиком: невидимые символы нулевой ширины и кавычки
_REMOVE = str.maketrans("", "", '\u200b\u200c\u200d\u2060\ufeff«»"“”„')


def norm_text(value: str | None) -> str | None:
    """title / company: без невидимых символов и кавычек, пробелы схлопнуты."""
    if value is None:
        return None
    return " ".join(value.translate(_REMOVE).split())


def norm_stack(items: list[str]) -> set[str]:
    """stack до словаря: только обрезка пробелов и casefold, пустые — прочь."""
    return {s for s in (item.strip().casefold() for item in items) if s}


def norm_location(value: str | None) -> set[str]:
    """location: множество городов; регистр и ё/е не важны; None — пусто."""
    if value is None:
        return set()
    parts = (p.strip().casefold().replace("ё", "е") for p in value.split(";"))
    return {p for p in parts if p}


PARSE_ERROR = "<ошибка разбора>"


@dataclass(frozen=True, slots=True)
class Pair:
    """Одна вакансия эталона и ответ модели на неё."""

    id: str
    gold: Vacancy
    pred: Vacancy | None  # None — ошибка разбора (в т.ч. упёрлась в предел)


@dataclass(frozen=True, slots=True)
class Mismatch:
    """Расхождение по полю — для разбора ошибок после подсчёта."""

    id: str
    gold: object
    pred: object


@dataclass(frozen=True, slots=True)
class FieldScore:
    correct: int
    total: int
    mismatches: tuple[Mismatch, ...]


def exact_score(pairs: Sequence[Pair], key: Callable[[Vacancy], object]) -> FieldScore:
    """Совпадение значения key(вакансия) у эталона и ответа; ошибка — промах."""
    mismatches: list[Mismatch] = []
    for pair in pairs:
        gold = key(pair.gold)
        pred = PARSE_ERROR if pair.pred is None else key(pair.pred)
        if pred != gold:
            mismatches.append(Mismatch(pair.id, gold, pred))
    return FieldScore(len(pairs) - len(mismatches), len(pairs), tuple(mismatches))


@dataclass(frozen=True, slots=True)
class StackDiff:
    """Что модель упустила (FN) и что добавила лишнего (FP) в одной вакансии."""

    id: str
    missed: frozenset[str]
    extra: frozenset[str]
    error: bool


@dataclass(frozen=True, slots=True)
class StackScore:
    tp: int
    fp: int
    fn: int
    empty_correct: int  # у скольких вакансий с [] в эталоне модель тоже дала []
    empty_total: int
    diffs: tuple[StackDiff, ...]

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def stack_score(
    pairs: Sequence[Pair],
    normalize: Callable[[list[str]], list[str]] | None = None,
) -> StackScore:
    """Micro P / R / F1: TP / FP / FN суммируются по всем вакансиям.

    normalize — нормализация ответа модели (эталон уже нормализован); None — без неё.
    """
    tp = fp = fn = empty_correct = empty_total = 0
    diffs: list[StackDiff] = []
    for pair in pairs:
        gold = norm_stack(pair.gold.stack)
        if pair.pred is None:
            pred = set()
        elif normalize is None:
            pred = norm_stack(pair.pred.stack)
        else:
            pred = norm_stack(normalize(pair.pred.stack))
        tp += len(gold & pred)
        fp += len(pred - gold)
        fn += len(gold - pred)
        if not gold:
            empty_total += 1
            if pair.pred is not None and not pred:
                empty_correct += 1
        if pair.pred is None or gold != pred:
            diffs.append(
                StackDiff(
                    pair.id,
                    frozenset(gold - pred),
                    frozenset(pred - gold),
                    pair.pred is None,
                )
            )
    return StackScore(tp, fp, fn, empty_correct, empty_total, tuple(diffs))


@dataclass(frozen=True, slots=True)
class SalaryScore:
    triple: FieldScore  # from, to, currency совпали вместе — главная цифра
    false: int  # в эталоне зарплаты нет, у модели есть число
    missed: int  # в эталоне есть, у модели нет числа
    wrong: int  # остальные промахи: числа разные, валюта без чисел…
    errors: int  # ошибка разбора


def _has_salary(v: Vacancy) -> bool:
    return v.salary_from is not None or v.salary_to is not None


def salary_score(pairs: Sequence[Pair]) -> SalaryScore:
    """Тройка целиком + разбивка промахов по видам."""
    triple = exact_score(pairs, lambda v: (v.salary_from, v.salary_to, v.currency))
    false = missed = errors = 0
    for pair in pairs:
        if pair.pred is None:
            errors += 1
            continue
        gold_has, pred_has = _has_salary(pair.gold), _has_salary(pair.pred)
        if pred_has and not gold_has:
            false += 1
        elif gold_has and not pred_has:
            missed += 1
    wrong = len(triple.mismatches) - false - missed - errors
    return SalaryScore(triple, false, missed, wrong, errors)


def confusion(
    pairs: Sequence[Pair], key: Callable[[Vacancy], str]
) -> Counter[tuple[str, str]]:
    """Сколько раз встретилась пара (эталон, ответ) — для grade / work_format."""
    return Counter(
        (key(p.gold), PARSE_ERROR if p.pred is None else key(p.pred)) for p in pairs
    )
