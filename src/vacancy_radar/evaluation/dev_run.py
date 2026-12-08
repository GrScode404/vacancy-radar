"""Прогон модели по отладочному набору: eval/dev/runs/<label>.json.

Каждая версия промпта — свой файл с меткой (v1, v2…): разницу между версиями
видно через git diff. Промпт правим по этим файлам, эталон только измеряет.
"""

import argparse
import hashlib
import json
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vacancy_radar.db import connect
from vacancy_radar.evaluation.dev_set import DEV_IDS
from vacancy_radar.evaluation.gold_template import load_sources
from vacancy_radar.extraction.llm import MODEL_NAME, extract, make_extractor
from vacancy_radar.extraction.prompt import SYSTEM_PROMPT

_RUNS_DIR = Path("eval/dev/runs")


def _parse_args(argv: Sequence[str] | None = None) -> tuple[str, bool]:
    """Ключи командной строки: метка прогона и включено ли размышление."""
    parser = argparse.ArgumentParser(
        prog="python -m vacancy_radar.evaluation.dev_run",
        description=f"Прогнать модель по отладочному набору → {_RUNS_DIR}/<label>.json",
    )
    parser.add_argument("label", help="метка версии промпта: v1, v2…")
    parser.add_argument(
        "--reasoning", action="store_true", help="модель думает перед ответом"
    )
    args = parser.parse_args(argv)
    return args.label, args.reasoning


def _render_thinking(label: str, thinking: dict[str, str]) -> str:
    """Размышления модели по вакансиям — Markdown, чтобы читать глазами."""
    parts = [f"# Размышления модели: {label}"]
    for vacancy_id, text in thinking.items():
        parts.append(f"## {vacancy_id}\n\n{text.strip()}")
    return "\n\n".join(parts) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    label, reasoning = _parse_args(argv)
    path = _RUNS_DIR / f"{label}.json"
    thinking_path = _RUNS_DIR / f"{label}.thinking.md"
    if path.exists() or thinking_path.exists():
        raise SystemExit(f"прогон {label} уже есть — возьми новую метку")

    with connect() as conn:
        sources = load_sources(conn, DEV_IDS)

    extractor = make_extractor(reasoning=reasoning)
    results: list[dict[str, Any]] = []
    thinking: dict[str, str] = {}
    for source in sources:
        start = time.perf_counter()
        r = extract(extractor, source.raw_text)
        seconds = round(time.perf_counter() - start, 1)
        results.append(
            {
                "id": source.external_id,
                "seconds": seconds,
                "input_tokens": r.input_tokens,
                "error": repr(r.error) if r.error else None,
                # сырой ответ модели — только когда он не прошёл валидацию
                "raw": None if r.vacancy else r.raw.content,
                "vacancy": r.vacancy.model_dump() if r.vacancy else None,
                "output_tokens": r.output_tokens,
                "thinking_chars": len(r.thinking),
            }
        )
        if r.thinking:
            thinking[source.external_id] = r.thinking
        print(f"{source.external_id}: {seconds} с, ошибка: {r.error is not None}")

    run = {
        "label": label,
        "model": MODEL_NAME,
        "reasoning": reasoning,
        "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:12],
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "results": results,
    }
    _RUNS_DIR.mkdir(parents=True, exist_ok=True)
    text = json.dumps(run, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")
    print(f"Результат: {path}")
    if thinking:
        thinking_path.write_text(_render_thinking(label, thinking), encoding="utf-8")
        print(f"Размышления: {thinking_path}")


if __name__ == "__main__":
    main()
