"""Детерминированные поля из шапки raw_text (вариант C, шаг 6).

Формат шапки задаёт scraper/extract.build_raw_text; он заморожен —
от него считается хеш raw_text.
"""

import re
from dataclasses import dataclass

_HEADER_END = "\n\n"
_COMPANY_PREFIX = "Компания: "
_SALARY_PREFIX = "Зарплата: "
_SALARY_RE = re.compile(
    r"Зарплата: "
    r"(?:от (?P<from_only>\d+)|до (?P<to_only>\d+)|(?P<low>\d+)(?:–(?P<high>\d+))?)"
    r"(?: (?P<currency>[A-Z]{3}))?"
    r"(?P<period> .+)?"
)


@dataclass(frozen=True, slots=True)
class Header:
    title: str
    company: str | None
    salary_from: int | None
    salary_to: int | None
    currency: str | None


def parse_header(raw_text: str) -> Header:
    """title, company и зарплата из шапки.
    Непонятная строка «Зарплата:» — ValueError.
    """
    head = raw_text.split(_HEADER_END, 1)[0]
    title, *lines = head.split("\n")
    company: str | None = None
    salary: tuple[int | None, int | None, str | None] = (None, None, None)
    for line in lines:
        if line.startswith(_COMPANY_PREFIX):
            company = line.removeprefix(_COMPANY_PREFIX)
        elif line.startswith(_SALARY_PREFIX):
            m = _SALARY_RE.fullmatch(line)
            if m is None:
                raise ValueError(f"неизвестный формат зарплаты в шапке: {line!r}")
            salary = _salary(m)
    salary_from, salary_to, currency = salary
    return Header(title, company, salary_from, salary_to, currency)


def _salary(m: re.Match[str]) -> tuple[int | None, int | None, str | None]:
    if m["period"]:  # не помесячно — по правилу разметки зарплаты нет
        return None, None, None
    if m["from_only"]:
        return int(m["from_only"]), None, m["currency"]
    if m["to_only"]:
        return None, int(m["to_only"]), m["currency"]
    low = int(m["low"])
    high = int(m["high"]) if m["high"] else low  # одно число → from = to
    return low, high, m["currency"]
