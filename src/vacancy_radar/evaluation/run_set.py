"""Прогон модели по набору вакансий: eval/<set>/runs/<label>.json.

dev — отладочный набор: по нему правим промпт. gold — эталон: только измеряем,
промпт по нему не правим. Каждая версия промпта — свой файл с меткой (v1, v2…),
разницу между версиями видно через git diff.
"""

import argparse
import hashlib
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vacancy_radar.db import connect
from vacancy_radar.evaluation.dev_set import DEV_IDS
from vacancy_radar.evaluation.gold_template import GOLD_IDS
from vacancy_radar.evaluation.sources import load_sources
from vacancy_radar.extraction.llm import (
    MAX_OUTPUT_TOKENS,
    MODEL_NAME,
    extract,
    make_extractor,
)
from vacancy_radar.extraction.prompt import SYSTEM_PROMPT

# Набор → (id вакансий в порядке прогона, папка для результатов).
_SETS: dict[str, tuple[tuple[str, ...], Path]] = {
    "dev": (DEV_IDS, Path("eval/dev/runs")),
    "gold": (GOLD_IDS, Path("eval/gold/runs")),
}


@dataclass(frozen=True, slots=True)
class _Args:
    label: str
    set_name: str
    reasoning: bool


def _parse_args(argv: Sequence[str] | None = None) -> _Args:
    """Ключи командной строки: метка, набор и включено ли размышление."""
    parser = argparse.ArgumentParser(
        prog="python -m vacancy_radar.evaluation.run_set",
        description="Прогнать модель по набору → eval/<set>/runs/<label>.json",
    )
    parser.add_argument("label", help="метка версии промпта: v1, v2…")
    parser.add_argument(
        "--set",
        dest="set_name",
        choices=sorted(_SETS),
        required=True,
        help="dev — отладочный набор, gold — эталон",
    )
    parser.add_argument(
        "--reasoning", action="store_true", help="модель думает перед ответом"
    )
    args = parser.parse_args(argv)
    return _Args(args.label, args.set_name, args.reasoning)


def _render_thinking(label: str, thinking: dict[str, str]) -> str:
    """Размышления модели по вакансиям — Markdown, чтобы читать глазами."""
    parts = [f"# Размышления модели: {label}"]
    for vacancy_id, text in thinking.items():
        parts.append(f"## {vacancy_id}\n\n{text.strip()}")
    return "\n\n".join(parts) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    ids, runs_dir = _SETS[args.set_name]
    path = runs_dir / f"{args.label}.json"
    thinking_path = runs_dir / f"{args.label}.thinking.md"
    if path.exists() or thinking_path.exists():
        raise SystemExit(
            f"прогон {args.label} ({args.set_name}) уже есть — возьми новую метку"
        )

    with connect() as conn:
        sources = load_sources(conn, ids)

    extractor = make_extractor(reasoning=args.reasoning)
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
        "label": args.label,
        "set": args.set_name,
        "model": MODEL_NAME,
        "num_predict": MAX_OUTPUT_TOKENS,
        "reasoning": args.reasoning,
        "prompt_sha256": hashlib.sha256(SYSTEM_PROMPT.encode()).hexdigest()[:12],
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "results": results,
    }
    runs_dir.mkdir(parents=True, exist_ok=True)
    text = json.dumps(run, ensure_ascii=False, indent=2)
    path.write_text(text + "\n", encoding="utf-8")
    print(f"Результат: {path}")
    if thinking:
        thinking_text = _render_thinking(args.label, thinking)
        thinking_path.write_text(thinking_text, encoding="utf-8")
        print(f"Размышления: {thinking_path}")


if __name__ == "__main__":
    main()
