"""Разбор текста вакансии LLM: raw_text → Vacancy (этап 2)."""

from dataclasses import dataclass
from typing import Any

from langchain.chat_models import init_chat_model
from langchain.messages import AIMessage
from langchain_core.runnables import Runnable

from vacancy_radar.extraction.prompt import build_messages
from vacancy_radar.extraction.schema import Vacancy

MODEL_NAME = "qwen3:8b"
# Предел выходных токенов (размышление + JSON). Нормальный ответ — до ~1 350;
# без предела зацикленное размышление идёт бесконечно: при переполнении окна
# Ollama сдвигает контекст и генерирует дальше (эталон, 33 000+ токенов).
MAX_OUTPUT_TOKENS = 4096
# Размышление перед ответом — настройка, выбранная на эталоне (v5r).
# Одна константа и для умолчания make_extractor, и для extraction/run.py:
# с ней же done_ids сравнивает строки vacancies и она же пишется в них.
REASONING = True


@dataclass(frozen=True)
class Extraction:
    """Результат разбора одной вакансии — и разобранный, и сырой."""

    vacancy: Vacancy | None  # None — ответ модели не прошёл валидацию
    raw: AIMessage  # что модель написала на самом деле
    error: BaseException | None
    input_tokens: int | None
    output_tokens: int | None  # с размышлением — вместе с ним
    thinking: str  # текст размышления; "" — если reasoning выключен


def make_extractor(
    model_name: str = MODEL_NAME, *, reasoning: bool = REASONING
) -> Runnable[Any, Any]:
    """Модель со structured output. Создаётся один раз на весь прогон."""

    model = init_chat_model(
        model_name,
        model_provider="ollama",
        temperature=0,
        num_ctx=16384,
        num_predict=MAX_OUTPUT_TOKENS,
        reasoning=reasoning,
    )
    return model.with_structured_output(Vacancy, include_raw=True)


def extract(extractor: Runnable[Any, Any], raw_text: str) -> Extraction:
    """Разобрать одну вакансию. Ошибку разбора не бросает — кладёт в результат."""
    result = extractor.invoke(build_messages(raw_text))
    raw: AIMessage = result["raw"]
    usage = raw.usage_metadata
    return Extraction(
        vacancy=result["parsed"],
        raw=raw,
        error=result["parsing_error"],
        input_tokens=usage["input_tokens"] if usage else None,
        output_tokens=usage["output_tokens"] if usage else None,
        thinking=raw.additional_kwargs.get("reasoning_content", ""),
    )
