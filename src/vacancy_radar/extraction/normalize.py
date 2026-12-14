"""Нормализация stack: приводит названия технологий к одному написанию.

Чистая функция без файлов, базы и модели. Применяется к ответу модели
(в оценке и при записи в таблицу vacancies); сам ответ модели в прогонах
хранится как есть. Правила — из labeling-rules.md.
"""

import re

# «X/Y», которые не делим: одно название или классы, а не две технологии.
# Ключи — после casefold.
_NO_SPLIT = frozenset({"pl/sql", "ci/cd", "tcp/ip", "ids/ips", "мис/камис"})

# Синонимы и варианты написания → каноничное название. Ключи — после casefold.
# Заполняется во втором куске.
_ALIASES: dict[str, str] = {
    # Правила разметки (labeling-rules.md, «Нормализация»).
    "k8s": "Kubernetes",
    "js": "JavaScript",
    "net": ".NET",
    "binja": "Binary Ninja",
    "win32 api": "WinAPI",
    "windows api": "WinAPI",
    "html5": "HTML",
    "css3": "CSS",
    "pytest": "pytest",
    "gitlab ci/cd": "GitLab CI",
    "microsoft word": "Word",
    "microsoft excel": "Excel",
    "microsoft powerpoint": "PowerPoint",
    "photoshop": "Adobe Photoshop",
    "1с-битрикс": "Bitrix",
    # Общеизвестные синонимы (не из наших вакансий).
    "postgres": "PostgreSQL",
    "golang": "Go",
    "reactjs": "React",
    "react.js": "React",
    "nodejs": "Node.js",
    "mssql": "MS SQL Server",
    "ms sql": "MS SQL Server",
    "microsoft sql server": "MS SQL Server",
    # Отладочный набор.
    "ue5": "Unreal Engine",
    "ue4": "Unreal Engine",
    "cm360": "Campaign Manager 360",
    "campaign manager 360 (cm360)": "Campaign Manager 360",
    "яндекс.метрика": "Яндекс Метрика",
    "яндекс.директ": "Яндекс Директ",
    # Эталон, одна вакансия (1000170174) — вклад завышен.
    "kendo": "Kendo UI",
    "d3": "D3.js",
    "c3": "C3.js",
}

# Конфигурации 1С: сокращение или название → каноничное (labeling-rules.md, «1С»).
# Ключи — после casefold.
_1C_CONFIGS = {
    "бух": "Бухгалтерия",
    "бп": "Бухгалтерия",
    "бухгалтерия": "Бухгалтерия",
    "зуп": "ЗУП",
    "ерп": "ERP",
    "erp": "ERP",
    "ут": "УТ",
    "до": "Документооборот",
    "документооборот": "Документооборот",
    "ух": "УХ",
}

# «1С», «1C» (латиницей), «1С: ERP 2.5», «1С Бухгалтерия», «1С-Битрикс».
_1C = re.compile(r"1[cс]([\s:-].*)?", re.IGNORECASE)
# Версия или платформа вместо конфигурации: «8.3», «Предприятие 8.x».
_1C_PLATFORM = re.compile(r"(предприятие)?\s*[\d.x]*", re.IGNORECASE)
_VERSION = re.compile(r"\s+[\d.x]+$", re.IGNORECASE)

# «Apache Kafka» → «Kafka»; «Apache» само по себе не трогаем.
_APACHE = re.compile(r"apache\s+(.+)", re.IGNORECASE)


def _clean(item: str) -> str:
    """Убрать пробелы по краям и схлопнуть внутренние."""
    return " ".join(item.split())


def _split(item: str) -> list[str]:
    """«C#/.NET» → [«C#», «.NET»], кроме исключений и известных названий."""
    key = item.casefold()
    if key in _NO_SPLIT or key in _ALIASES:
        return [item]
    return [part for part in (_clean(p) for p in item.split("/")) if part]


def _fix_1c(item: str) -> str:
    """Написание 1С: кириллицей, конфигурация через двоеточие, без версий."""
    match = _1C.fullmatch(item)
    if match is None:
        return item
    rest = match.group(1) or ""
    if rest.startswith("-"):  # «1С-Битрикс» — дальше по словарю
        return "1С" + rest
    rest = _VERSION.sub("", rest.lstrip(" :").strip())
    if _1C_PLATFORM.fullmatch(rest):
        return "1С"
    return "1С:" + _1C_CONFIGS.get(rest.casefold(), rest)


def _canonical(item: str) -> str:
    """Написание 1С, префикс Apache, затем словарь."""
    item = _fix_1c(item)
    if match := _APACHE.fullmatch(item):
        item = match.group(1)
    return _ALIASES.get(item.casefold(), item)


def _is_1c(name: str) -> bool:
    return name == "1С" or name.startswith("1С:")


def _with_1c(name: str) -> str:
    """«ЗУП» → «1С:ЗУП», если это сокращение конфигурации; иначе как есть."""
    config = _1C_CONFIGS.get(name.casefold())
    return name if config is None else "1С:" + config


def normalize_stack(items: list[str], *, context_1c: bool = True) -> list[str]:
    """Нормализовать список технологий; повторы убрать, порядок сохранить.

    context_1c: если в списке есть 1С, голые сокращения конфигураций
    («ЗУП», «ДО») становятся «1С:…». Выключается для замера вклада правила.
    """
    names = [_canonical(p) for raw in items for p in _split(_clean(raw))]
    if context_1c and any(_is_1c(name) for name in names):
        names = [_with_1c(name) for name in names]
    result: list[str] = []
    seen: set[str] = set()
    for name in names:
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            result.append(name)
    return result
