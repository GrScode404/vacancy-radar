"""Отладочный набор этапа 2: на нём правим промпт, эталон только измеряет.

Тексты выгружаются в eval/dev/texts/<id>.txt, чтобы сверять ответы модели
с текстом. Что проверяет каждая вакансия — в progress.md (этап 2, шаг 5).
"""

from pathlib import Path

from vacancy_radar.db import connect
from vacancy_radar.evaluation.gold_template import GOLD_IDS
from vacancy_radar.evaluation.sources import load_sources, write_texts

DEV_IDS: tuple[str, ...] = (
    "1000170621",  # Junior Python; зарплаты нет, «Москва/Вологда»
    "1000166709",  # Senior DevOps; зарплата в JSON-LD, длинный стек
    "1000169767",  # технический лидер (php); тег против заголовка
    "1000170228",  # тестировщик; инструменты против понятий
    "1000169740",  # «Старший VFX-художник» без тега → senior
    "1000170185",  # главный специалист ОВиК → unknown; не-IT
    "1000170139",  # слесарь; сумма в тексте; stack = []
    "1000170645",  # контекстная реклама; сумма в тексте, IT-смежная
    "1000170282",  # зарплата в тексте, одно число, «до вычета»; ведущий … отдела
)

_TEXTS_DIR = Path("eval/dev/texts")


def main() -> None:
    overlap = set(DEV_IDS) & set(GOLD_IDS)
    if overlap:
        raise SystemExit(f"вакансии эталона в отладочном наборе: {sorted(overlap)}")
    with connect() as conn:
        sources = load_sources(conn, DEV_IDS)
    write_texts(sources, _TEXTS_DIR)
    print(f"Тексты: {len(sources)} файлов в {_TEXTS_DIR}/")


if __name__ == "__main__":
    main()
