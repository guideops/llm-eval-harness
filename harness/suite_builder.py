from __future__ import annotations

from importlib import import_module
from pathlib import Path
from typing import Any

import yaml

from harness.config import SuiteConfig, TaskSpec, load_suite


TRACK_MODULES = {
    "coding": "harness.tasks.coding",
    "reasoning": "harness.tasks.reasoning",
    "instruction": "harness.tasks.instruction",
    "longcontext": "harness.tasks.longcontext",
    "showcase": "harness.tasks.showcase",
}


def available_tracks() -> list[str]:
    return list(TRACK_MODULES)


def tasks_for_tracks(tracks: list[str]) -> list[TaskSpec]:
    tasks: list[TaskSpec] = []
    unknown = [track for track in tracks if track not in TRACK_MODULES]
    if unknown:
        raise ValueError(f"unknown tracks: {', '.join(unknown)}")
    for track in tracks:
        module = import_module(TRACK_MODULES[track])
        tasks.extend(module.default_tasks())
    return tasks


def task_catalog(tracks: list[str] | None = None) -> list[dict[str, Any]]:
    selected_tracks = tracks or available_tracks()
    tasks = tasks_for_tracks(selected_tracks)
    return [
        {
            "id": task.id,
            "track": task.track,
            "scorer": task.scorer,
            "max_tokens": task.max_tokens,
            "has_gold": task.gold is not None,
            "tests": len(task.tests),
            "has_json_schema": task.json_schema is not None,
            "constraints": sorted(task.constraints),
            "prompt_preview": _preview(task.prompt),
        }
        for task in tasks
    ]


def suite_summary(path: Path) -> dict[str, Any]:
    suite = load_suite(path)
    tracks: dict[str, int] = {}
    scorers: dict[str, int] = {}
    for task in suite.tasks:
        tracks[task.track] = tracks.get(task.track, 0) + 1
        scorers[task.scorer] = scorers.get(task.scorer, 0) + 1
    return {
        "name": suite.name,
        "path": str(path),
        "models": suite.models,
        "model_count": len(suite.models),
        "tasks": len(suite.tasks),
        "repeats": suite.repeats,
        "concurrency": suite.concurrency,
        "timeout_s": suite.timeout_s,
        "max_retries": suite.max_retries,
        "max_cost_usd": suite.max_cost_usd,
        "expected_rows": len(suite.models) * len(suite.tasks) * suite.repeats,
        "tracks": dict(sorted(tracks.items())),
        "scorers": dict(sorted(scorers.items())),
        "task_rows": [
            {
                "id": task.id,
                "track": task.track,
                "scorer": task.scorer,
                "max_tokens": task.max_tokens,
                "prompt_preview": _preview(task.prompt),
            }
            for task in suite.tasks
        ],
    }


def update_suite_models(
    suite_path: Path,
    add: list[str] | None = None,
    remove: list[str] | None = None,
    output: Path | None = None,
    write: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    suite = load_suite(suite_path)
    old_models = list(suite.models)
    remove_set = set(remove or [])
    new_models = [model for model in old_models if model not in remove_set]
    for model in add or []:
        if model not in new_models:
            new_models.append(model)
    updated = suite.model_copy(update={"models": new_models})

    write_path = output or suite_path
    should_write = write or output is not None
    if should_write:
        if output is not None and output.exists() and not force:
            raise FileExistsError(f"{output} already exists; pass --force to overwrite")
        write_suite(write_path, updated, force=True)

    return {
        "suite_path": str(suite_path),
        "output": str(write_path) if should_write else None,
        "written": should_write,
        "old_models": old_models,
        "new_models": new_models,
        "added": [model for model in new_models if model not in old_models],
        "removed": [model for model in old_models if model not in new_models],
        "unchanged": old_models == new_models,
    }


def clone_suite(source: Path, output: Path, name: str | None = None, force: bool = False) -> dict[str, Any]:
    suite = load_suite(source)
    cloned = suite.model_copy(update={"name": name or suite.name})
    path = write_suite(output, cloned, force=force)
    return {
        "source": str(source),
        "output": str(path),
        "name": cloned.name,
        "models": cloned.models,
        "tasks": len(cloned.tasks),
        "expected_rows": len(cloned.models) * len(cloned.tasks) * cloned.repeats,
    }


def build_suite(
    name: str,
    tracks: list[str],
    models: list[str],
    repeats: int = 1,
    concurrency: int = 2,
    timeout_s: float = 120.0,
    max_retries: int = 1,
    retry_backoff_s: float = 0.5,
    judge_model: str | None = None,
    max_cost_usd: float | None = None,
) -> SuiteConfig:
    return SuiteConfig(
        name=name,
        repeats=repeats,
        concurrency=concurrency,
        timeout_s=timeout_s,
        max_retries=max_retries,
        retry_backoff_s=retry_backoff_s,
        judge_model=judge_model,
        max_cost_usd=max_cost_usd,
        models=models,
        tasks=tasks_for_tracks(tracks),
    )


def write_suite(path: Path, suite: SuiteConfig, force: bool = False) -> Path:
    if path.exists() and not force:
        raise FileExistsError(f"{path} already exists; pass --force to overwrite")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _strip_empty(suite.model_dump(mode="json"))
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=False), encoding="utf-8")
    return path


def _strip_empty(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _strip_empty(item)
            for key, item in value.items()
            if item not in (None, [], {}, "")
        }
    if isinstance(value, list):
        return [_strip_empty(item) for item in value]
    return value


def _preview(text: str, limit: int = 120) -> str:
    clean = " ".join((text or "").split())
    return clean if len(clean) <= limit else f"{clean[: limit - 3]}..."
