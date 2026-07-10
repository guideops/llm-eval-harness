from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field


ROOT = Path(__file__).resolve().parents[1]
VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def load_env() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv("/root/agentic-workspace/.env")


class ModelSpec(BaseModel):
    name: str
    provider: Literal["anthropic_native", "openrouter", "ollama", "mock"]
    id: str
    enabled: bool = True
    effort: str | None = None
    temperature: float | None = None
    seed: int | None = None
    max_tokens: int = 2048
    context_window_tokens: int | None = None
    price_input_per_million: float = 0.0
    price_output_per_million: float = 0.0
    extra: dict[str, Any] = Field(default_factory=dict)


class TaskSpec(BaseModel):
    id: str
    track: Literal[
        "coding",
        "reasoning",
        "instruction",
        "longcontext",
        "showcase",
        "classification",
        "extraction",
        "refusal",
        "summarization",
    ]
    prompt: str
    system: str | None = None
    prompt_cache: bool = False
    max_tokens: int | None = None
    scorer: str = "exact"
    gold: str | float | int | None = None
    labels: list[str] = Field(default_factory=list)
    tests: list[str] = Field(default_factory=list)
    json_schema: dict[str, Any] | None = None
    constraints: dict[str, Any] = Field(default_factory=dict)
    rubric: str | None = None
    image_paths: list[str] = Field(default_factory=list)
    interactions: list[dict[str, Any]] = Field(default_factory=list)


class SuiteConfig(BaseModel):
    name: str
    repeats: int = 1
    concurrency: int = 2
    timeout_s: float = 120.0
    max_retries: int = 2
    retry_backoff_s: float = 1.0
    judge_model: str | None = None
    max_cost_usd: float | None = None
    models: list[str] = Field(default_factory=list)
    includes: list[str] = Field(default_factory=list)
    tasks: list[TaskSpec] = Field(default_factory=list)


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return data


def load_models(path: Path | None = None) -> list[ModelSpec]:
    data = _read_yaml(path or ROOT / "harness" / "models.yaml")
    return [ModelSpec(**item) for item in data.get("models", [])]


def load_suite(path: Path) -> SuiteConfig:
    suite = SuiteConfig(**_read_yaml(path))
    if not suite.includes:
        return suite
    tasks = list(suite.tasks)
    seen = {task.id for task in tasks}
    for include in suite.includes:
        include_path = Path(include)
        if not include_path.is_absolute():
            include_path = path.parent / include_path
        included = load_suite(include_path)
        for task in included.tasks:
            if task.id in seen:
                raise ValueError(f"duplicate task id '{task.id}' from include {include}")
            seen.add(task.id)
            tasks.append(task)
    if not tasks:
        raise ValueError(f"{path} resolved to zero tasks")
    return suite.model_copy(update={"tasks": tasks})


def model_rows(
    models: list[ModelSpec],
    include_disabled: bool = False,
    provider: str | None = None,
) -> list[dict[str, Any]]:
    rows = []
    for model in models:
        if not include_disabled and not model.enabled:
            continue
        if provider and model.provider != provider:
            continue
        rows.append(
            {
                "name": model.name,
                "provider": model.provider,
                "id": model.id,
                "enabled": model.enabled,
                "effort": model.effort,
                "max_tokens": model.max_tokens,
                "context_window_tokens": model.context_window_tokens,
                "price_input_per_million": model.price_input_per_million,
                "price_output_per_million": model.price_output_per_million,
            }
        )
    return sorted(rows, key=lambda row: (row["provider"], row["name"]))


def selected_models(
    suite: SuiteConfig,
    models: list[ModelSpec],
    mock: bool,
    model_names: list[str] | None = None,
    effort_values: list[str] | None = None,
) -> list[ModelSpec]:
    wanted_models = model_names if model_names is not None else suite.models
    if wanted_models:
        wanted = set(wanted_models)
        candidates = [m for m in models if m.name in wanted or m.id in wanted]
    else:
        candidates = [m for m in models if m.enabled]
    candidates = expand_effort_sweep(candidates, effort_values)
    if mock:
        return [m.model_copy(update={"provider": "mock", "id": m.name}) for m in candidates]
    return candidates


def validate_effort_values(effort_values: list[str] | None) -> list[str]:
    if not effort_values:
        return []
    seen = set()
    normalized = []
    for value in effort_values:
        effort = value.strip().lower()
        if effort not in VALID_EFFORTS:
            raise ValueError(f"unknown effort: {value}")
        if effort not in seen:
            seen.add(effort)
            normalized.append(effort)
    return normalized


def expand_effort_sweep(models: list[ModelSpec], effort_values: list[str] | None) -> list[ModelSpec]:
    efforts = validate_effort_values(effort_values)
    if not efforts:
        return models
    expanded: list[ModelSpec] = []
    for model in models:
        if model.provider != "anthropic_native":
            expanded.append(model)
            continue
        for effort in efforts:
            expanded.append(
                model.model_copy(
                    update={
                        "name": f"{model.name}-effort-{effort}",
                        "effort": effort,
                    }
                )
            )
    return expanded


def unknown_model_names(models: list[ModelSpec], wanted_models: list[str] | None) -> list[str]:
    if not wanted_models:
        return []
    known = {value for model in models for value in (model.name, model.id)}
    return [name for name in wanted_models if name not in known]


def selected_judge_model(
    suite: SuiteConfig,
    models: list[ModelSpec],
    mock: bool,
) -> ModelSpec | None:
    wanted = suite.judge_model or "claude-opus-4-8-native"
    for model in models:
        if model.enabled and (model.name == wanted or model.id == wanted):
            if mock:
                return model.model_copy(update={"provider": "mock", "id": model.name})
            return model
    return None
