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


def _canonical(item: str) -> str:
    """Убрать префикс Apache, затем заменить по словарю."""
    if match := _APACHE.fullmatch(item):
        item = match.group(1)
    return _ALIASES.get(item.casefold(), item)


def normalize_stack(items: list[str]) -> list[str]:
    """Нормализовать список технологий; повторы убрать, порядок сохранить."""
    result: list[str] = []
    seen: set[str] = set()
    for raw in items:
        for part in _split(_clean(raw)):
            name = _canonical(part)
            key = name.casefold()
            if name and key not in seen:
                seen.add(key)
                result.append(name)
    return result
