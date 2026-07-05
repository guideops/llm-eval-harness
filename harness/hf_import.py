from __future__ import annotations

import itertools
import re
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

from harness.config import SuiteConfig, TaskSpec
from harness.suite_builder import write_suite


DEFAULT_PROMPT_TEMPLATE = "{question}\nReturn only the final answer."


def load_hf_rows(
    dataset: str,
    split: str = "train",
    config: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError("Install dataset import support with `uv sync --extra datasets`.") from exc

    if limit < 1:
        raise ValueError("limit must be at least 1")
    loaded = load_dataset(dataset, config, split=split) if config else load_dataset(dataset, split=split)
    return [dict(row) for row in itertools.islice(loaded, limit)]


def tasks_from_rows(
    rows: Iterable[dict[str, Any]],
    dataset: str,
    question_field: str,
    answer_field: str,
    id_field: str | None = None,
    track: str = "reasoning",
    scorer: str = "exact",
    prompt_template: str = DEFAULT_PROMPT_TEMPLATE,
    max_tokens: int | None = 256,
    start_index: int = 1,
) -> list[TaskSpec]:
    tasks: list[TaskSpec] = []
    for offset, row in enumerate(rows, start=start_index):
        if question_field not in row:
            raise KeyError(f"missing question field {question_field!r} in row {offset}")
        if answer_field not in row:
            raise KeyError(f"missing answer field {answer_field!r} in row {offset}")
        task_id = _task_id(dataset, row.get(id_field) if id_field else None, offset)
        prompt = prompt_template.format_map(_SafeRow({**row, "question": row[question_field]}))
        tasks.append(
            TaskSpec(
                id=task_id,
                track=track,  # type: ignore[arg-type]
                prompt=prompt,
                max_tokens=max_tokens,
                scorer=scorer,
                gold=_stringify(row[answer_field]),
            )
        )
    return tasks


def build_hf_suite_from_rows(
    rows: Iterable[dict[str, Any]],
    name: str,
    dataset: str,
    models: list[str],
    question_field: str,
    answer_field: str,
    id_field: str | None = None,
    track: str = "reasoning",
    scorer: str = "exact",
    prompt_template: str = DEFAULT_PROMPT_TEMPLATE,
    max_tokens: int | None = 256,
    repeats: int = 1,
    concurrency: int = 2,
    timeout_s: float = 120.0,
    max_cost_usd: float | None = None,
) -> SuiteConfig:
    return SuiteConfig(
        name=name,
        repeats=repeats,
        concurrency=concurrency,
        timeout_s=timeout_s,
        max_cost_usd=max_cost_usd,
        models=models,
        tasks=tasks_from_rows(
            rows,
            dataset=dataset,
            question_field=question_field,
            answer_field=answer_field,
            id_field=id_field,
            track=track,
            scorer=scorer,
            prompt_template=prompt_template,
            max_tokens=max_tokens,
        ),
    )


def write_hf_suite(
    output: Path,
    name: str,
    dataset: str,
    split: str,
    config: str | None,
    models: list[str],
    question_field: str,
    answer_field: str,
    id_field: str | None = None,
    track: str = "reasoning",
    scorer: str = "exact",
    prompt_template: str = DEFAULT_PROMPT_TEMPLATE,
    max_tokens: int | None = 256,
    limit: int = 20,
    repeats: int = 1,
    concurrency: int = 2,
    timeout_s: float = 120.0,
    max_cost_usd: float | None = None,
    force: bool = False,
) -> Path:
    rows = load_hf_rows(dataset=dataset, split=split, config=config, limit=limit)
    suite = build_hf_suite_from_rows(
        rows,
        name=name,
        dataset=dataset,
        models=models,
        question_field=question_field,
        answer_field=answer_field,
        id_field=id_field,
        track=track,
        scorer=scorer,
        prompt_template=prompt_template,
        max_tokens=max_tokens,
        repeats=repeats,
        concurrency=concurrency,
        timeout_s=timeout_s,
        max_cost_usd=max_cost_usd,
    )
    return write_suite(output, suite, force=force)


class _SafeRow(defaultdict[str, str]):
    def __init__(self, row: dict[str, Any]) -> None:
        super().__init__(str)
        self.update({key: _stringify(value) for key, value in row.items()})

    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _task_id(dataset: str, source_id: Any, index: int) -> str:
    suffix = _slug(_stringify(source_id)) if source_id not in (None, "") else f"{index:04d}"
    return f"hf_{_slug(dataset)}_{suffix}"


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    return slug[:80] or "row"


def _stringify(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return "\n".join(str(item) for item in value)
    return str(value)
