from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, model_validator


ROOT = Path(__file__).resolve().parents[1]
VALID_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def load_env() -> None:
    load_dotenv(ROOT / ".env")
    load_dotenv("/root/agentic-workspace/.env")


class ModelSpec(BaseModel):
    name: str
    provider: Literal["anthropic_native", "openrouter", "ollama", "mock", "http_endpoint"]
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
        "gate",
    ]
    prompt: str = ""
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
    # Gate/endpoint additions: named identity (maps to provider auth headers),
    # multi-turn user messages, and whether scorers see the final reply or the
    # whole conversation. `history` is runner-internal conversation state.
    identity: str | None = None
    turns: list[str] = Field(default_factory=list)
    score_scope: Literal["final", "conversation"] = "final"
    history: list[dict[str, str]] = Field(default_factory=list)

    @model_validator(mode="after")
    def _require_prompt_or_turns(self) -> "TaskSpec":
        if not self.prompt and not self.turns:
            raise ValueError(f"task '{self.id}' needs a prompt or turns")
        return self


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
    # Inline model definitions (merged with harness/models.yaml) so a suite —
    # especially one built from a dict in CI — can carry its own endpoint model.
    model_defs: list[ModelSpec] = Field(default_factory=list)


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return data


def load_models(path: Path | None = None) -> list[ModelSpec]:
    data = _read_yaml(path or ROOT / "harness" / "models.yaml")
    return [ModelSpec(**item) for item in data.get("models", [])]


def expand_matrix(data: dict[str, Any]) -> dict[str, Any]:
    """Expand identity-scoped matrix entries into ordinary tasks.

    Each matrix entry is a task template plus an `identities` mapping; every
    identity becomes one task (`<id>__<identity>`) with that identity's field
    overrides applied. Expansion happens before validation so the run pipeline
    only ever sees plain tasks.
    """
    matrix = data.get("matrix") or []
    if not matrix:
        return data
    tasks = list(data.get("tasks", []))
    for entry in matrix:
        if not isinstance(entry, dict) or not entry.get("id"):
            raise ValueError("matrix entries must be mappings with an 'id'")
        identities = entry.get("identities")
        if not isinstance(identities, dict) or not identities:
            raise ValueError(f"matrix entry '{entry['id']}' requires a non-empty identities mapping")
        base = {key: value for key, value in entry.items() if key != "identities"}
        for identity, overrides in identities.items():
            if overrides is not None and not isinstance(overrides, dict):
                raise ValueError(f"matrix entry '{entry['id']}' identity '{identity}' overrides must be a mapping")
            tasks.append(
                {
                    **base,
                    **(overrides or {}),
                    "id": f"{base['id']}__{identity}",
                    "identity": identity,
                }
            )
    out = {key: value for key, value in data.items() if key != "matrix"}
    out["tasks"] = tasks
    return out


def load_suite_dict(data: dict[str, Any], base_dir: Path | None = None) -> SuiteConfig:
    """Build a suite from an in-memory dict — same validation path as YAML.

    Lets CI generate suites (e.g. adversarial prompt matrices) programmatically
    without writing a file. Includes are resolved relative to `base_dir`.
    """
    if not isinstance(data, dict):
        raise ValueError("suite data must be a mapping")
    suite = SuiteConfig(**expand_matrix(data))
    return _resolve_includes(suite, base_dir or Path.cwd(), source="<dict>")


def load_suite(path: Path) -> SuiteConfig:
    suite = SuiteConfig(**expand_matrix(_read_yaml(path)))
    return _resolve_includes(suite, path.parent, source=str(path))


def _resolve_includes(suite: SuiteConfig, base_dir: Path, source: str) -> SuiteConfig:
    if not suite.includes:
        return suite
    tasks = list(suite.tasks)
    seen = {task.id for task in tasks}
    for include in suite.includes:
        include_path = Path(include)
        if not include_path.is_absolute():
            include_path = base_dir / include_path
        included = load_suite(include_path)
        for task in included.tasks:
            if task.id in seen:
                raise ValueError(f"duplicate task id '{task.id}' from include {include}")
            seen.add(task.id)
            tasks.append(task)
    if not tasks:
        raise ValueError(f"{source} resolved to zero tasks")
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
    models = merge_model_defs(models, suite)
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


def merge_model_defs(models: list[ModelSpec], suite: SuiteConfig) -> list[ModelSpec]:
    """Global models plus the suite's inline model_defs (inline wins on name)."""
    if not suite.model_defs:
        return models
    inline_names = {m.name for m in suite.model_defs}
    return [m for m in models if m.name not in inline_names] + list(suite.model_defs)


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
