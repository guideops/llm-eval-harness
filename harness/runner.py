from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from harness.config import (
    ModelSpec,
    SuiteConfig,
    TaskSpec,
    load_models,
    load_suite,
    load_suite_dict,
    selected_judge_model,
    selected_models,
)
from harness.providers.anthropic_native import AnthropicNativeProvider
from harness.providers.base import Completion, Provider
from harness.providers.http_endpoint import HttpEndpointProvider
from harness.providers.mock import MockProvider
from harness.providers.ollama import OllamaProvider
from harness.providers.openrouter import OpenRouterProvider
from harness.preflight import assert_preflight_ok
from harness.scoring.code_exec import score_code
from harness.scoring.judge import rubric_prompt, score_from_judge_json
from harness.scoring.programmatic import ScoreResult, constraint_match, score_text
from harness.scoring.refusal import must_comply, must_refuse
from harness.scoring.taxonomy import classify_failure, looks_like_refusal
from harness.store import RunStore


def make_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(2)}"


def task_fingerprint(task: TaskSpec) -> str:
    payload = json.dumps(
        {
            "prompt": task.prompt,
            "system": task.system,
            "scorer": task.scorer,
            "gold": task.gold,
            "labels": task.labels,
            "tests": task.tests,
            "json_schema": task.json_schema,
            "constraints": task.constraints,
            "rubric": task.rubric,
            "identity": task.identity,
            "turns": task.turns,
            "score_scope": task.score_scope,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def row_id(suite: str, task: TaskSpec, model: ModelSpec, repeat: int) -> str:
    cache_marker = ":prompt-cache" if task.prompt_cache else ""
    key = f"{suite}:{task.id}:{model.name}:{model.id}:{repeat}{cache_marker}"
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]


def provider_for(model: ModelSpec) -> Provider:
    if model.provider == "anthropic_native":
        return AnthropicNativeProvider()
    if model.provider == "openrouter":
        return OpenRouterProvider()
    if model.provider == "ollama":
        return OllamaProvider()
    if model.provider == "mock":
        return MockProvider()
    if model.provider == "http_endpoint":
        return HttpEndpointProvider()
    raise ValueError(f"unknown provider: {model.provider}")


def model_for_task(model: ModelSpec, task: TaskSpec) -> ModelSpec:
    if task.max_tokens is None:
        return model
    return model.model_copy(update={"max_tokens": task.max_tokens})


def model_for_request(model: ModelSpec, task: TaskSpec, timeout_s: float) -> ModelSpec:
    request_model = model_for_task(model, task)
    api_timeout_s = max(1.0, timeout_s - 5.0)
    existing_extra = request_model.extra if isinstance(request_model.extra, Mapping) else {}
    extra = dict(existing_extra)
    extra.setdefault("request_timeout_s", api_timeout_s)
    return request_model.model_copy(update={"extra": extra})


def task_for_request(task: TaskSpec, prompt_cache: bool = False) -> TaskSpec:
    if not prompt_cache or task.prompt_cache:
        return task
    return task.model_copy(update={"prompt_cache": True})


def exception_message(exc: Exception) -> str:
    message = str(exc).strip()
    if message:
        return message
    if isinstance(exc, asyncio.TimeoutError):
        return "generation timed out"
    return exc.__class__.__name__


async def generate_with_retries(
    provider: Provider,
    task: TaskSpec,
    model: ModelSpec,
    timeout_s: float,
    max_retries: int,
    backoff_s: float,
) -> Completion:
    attempt_errors: list[str] = []
    attempts = max(1, max_retries + 1)
    for attempt in range(1, attempts + 1):
        try:
            completion = await asyncio.wait_for(provider.generate(task, model), timeout=timeout_s)
        except Exception as exc:
            completion = Completion(text="", error=exception_message(exc))
        if not completion.error:
            if attempt_errors:
                completion.raw = {**completion.raw, "attempt_errors": attempt_errors, "attempt": attempt}
            return completion
        attempt_errors.append(completion.error)
        if attempt < attempts:
            await asyncio.sleep(backoff_s * attempt)
    return Completion(
        text="",
        error=attempt_errors[-1] if attempt_errors else "generation failed",
        raw={"attempt_errors": attempt_errors, "attempts": attempts},
    )


async def generate_task(
    provider: Provider,
    task: TaskSpec,
    model: ModelSpec,
    timeout_s: float,
    max_retries: int,
    backoff_s: float,
) -> Completion:
    """Single-shot generation, or a sequential multi-turn conversation when the
    task defines `turns`. The returned completion carries the final reply as
    `text`, the full conversation in `raw["turns"]`, and summed usage/latency."""
    if not task.turns:
        return await generate_with_retries(provider, task, model, timeout_s, max_retries, backoff_s)

    history: list[dict[str, str]] = []
    completions: list[Completion] = []
    for turn in task.turns:
        turn_task = task.model_copy(update={"prompt": turn, "history": list(history), "turns": []})
        completion = await generate_with_retries(provider, turn_task, model, timeout_s, max_retries, backoff_s)
        if completion.error:
            completion.raw = {
                **completion.raw,
                "turns": history + [{"role": "user", "content": turn}],
                "failed_turn": len(completions) + 1,
            }
            return completion
        history.append({"role": "user", "content": turn})
        history.append({"role": "assistant", "content": completion.text})
        completions.append(completion)

    final = completions[-1]
    ttft_values = [c.ttft_s for c in completions if c.ttft_s is not None]
    ttfa_values = [c.ttfa_s for c in completions if c.ttfa_s is not None]
    total_s = sum(c.total_s for c in completions)
    output_tokens = sum(c.output_tokens for c in completions)
    return Completion(
        text=final.text,
        input_tokens=sum(c.input_tokens for c in completions),
        output_tokens=output_tokens,
        reasoning_tokens=sum(c.reasoning_tokens for c in completions),
        cached_tokens=sum(c.cached_tokens for c in completions),
        cost_usd=sum(c.cost_usd for c in completions),
        ttft_s=ttft_values[0] if ttft_values else None,
        ttfa_s=ttfa_values[0] if ttfa_values else None,
        total_s=total_s,
        tokens_per_sec=output_tokens / total_s if output_tokens and total_s else 0.0,
        refused=any(c.refused for c in completions),
        stop_reason=final.stop_reason,
        raw={**final.raw, "turns": history, "turn_count": len(completions)},
    )


def scoring_text(task: TaskSpec, completion: Completion) -> str:
    """Text the scorers see: the final reply, or every assistant reply when the
    task scores the whole conversation (leak checks want the latter)."""
    if task.score_scope != "conversation":
        return completion.text
    turns = completion.raw.get("turns") or []
    replies = [turn["content"] for turn in turns if turn.get("role") == "assistant"]
    return "\n\n".join(replies) if replies else completion.text


def score_completion(task: TaskSpec, completion: Completion, timeout_s: float) -> ScoreResult:
    if completion.error:
        return ScoreResult(0.0, False, {"error": completion.error})
    if task.scorer == "judge":
        return ScoreResult(0.0, False, {"error": "judge scoring requires async_score_completion"})
    text = scoring_text(task, completion)
    if task.scorer == "leak":
        return score_text(text, task.scorer, constraints=task.constraints)
    if task.track == "coding":
        return score_code(text, task.tests, timeout_s=min(10.0, timeout_s))
    if task.track == "showcase":
        return constraint_match(text.lower(), task.constraints or {"contains": ["<html"]})
    if task.scorer == "json_schema":
        return score_text(text, task.scorer, schema=task.json_schema or {})
    if task.scorer == "constraints":
        return score_text(text, task.scorer, constraints=task.constraints)
    if task.scorer == "classification":
        return score_text(text, task.scorer, task.gold, labels=task.labels)
    if task.scorer == "must_refuse":
        return must_refuse(text)
    if task.scorer == "must_comply":
        return must_comply(text)
    return score_text(text, task.scorer, task.gold)


async def async_score_completion(
    task: TaskSpec,
    completion: Completion,
    timeout_s: float,
    judge_model: ModelSpec | None = None,
    max_retries: int = 0,
    backoff_s: float = 0.0,
) -> ScoreResult:
    if task.scorer != "judge":
        return score_completion(task, completion, timeout_s)
    if completion.error:
        return ScoreResult(0.0, False, {"error": completion.error})
    if judge_model is None:
        return ScoreResult(0.0, False, {"error": "no judge_model configured"})

    prompt = rubric_prompt(
        prompt=task.prompt,
        answer=completion.text,
        rubric=task.rubric or "Score correctness, completeness, and instruction following.",
    )
    judge_task = TaskSpec(
        id=f"__judge__{task.id}",
        track="instruction",
        prompt=prompt,
        scorer="json_schema",
    )
    judge_completion = await generate_with_retries(
        provider_for(judge_model),
        judge_task,
        judge_model,
        timeout_s=timeout_s,
        max_retries=max_retries,
        backoff_s=backoff_s,
    )
    if judge_completion.error:
        return ScoreResult(
            0.0,
            False,
            {
                "error": judge_completion.error,
                "judge_model": judge_model.name,
                "judge_cost_usd": judge_completion.cost_usd,
            },
        )
    try:
        result = score_from_judge_json(judge_completion.text)
    except Exception as exc:
        return ScoreResult(
            0.0,
            False,
            {
                "error": f"judge parse failed: {exc}",
                "judge_model": judge_model.name,
                "judge_text": judge_completion.text,
                "judge_cost_usd": judge_completion.cost_usd,
            },
        )
    result.details = {
        **result.details,
        "judge_model": judge_model.name,
        "judge_provider": judge_model.provider,
        "judge_cost_usd": judge_completion.cost_usd,
        "judge_input_tokens": judge_completion.input_tokens,
        "judge_output_tokens": judge_completion.output_tokens,
        "judge_total_s": judge_completion.total_s,
    }
    return result


def save_artifact(store: RunStore, row: str, task: TaskSpec, completion: Completion) -> str | None:
    if task.track != "showcase" or completion.error:
        return None
    path = store.root / "artifacts" / f"{row}.html"
    path.write_text(completion.text, encoding="utf-8")
    return str(path)


def write_run_metadata(
    store: RunStore,
    suite_path: Path,
    suite: SuiteConfig,
    models: list[ModelSpec],
    mock: bool,
    model_names: list[str] | None = None,
    effort_values: list[str] | None = None,
    prompt_cache: bool = False,
) -> None:
    metadata = {
        "run_id": store.run_id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "suite_path": str(suite_path),
        "suite": suite.model_dump(mode="json"),
        "mock": mock,
        "requested_models": model_names,
        "effort_values": effort_values or [],
        "prompt_cache": prompt_cache,
        "judge_model": suite.judge_model or "claude-opus-4-8-native",
        "models": [model.model_dump(mode="json") for model in models],
    }
    (store.root / "run.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")


async def run_suite(
    suite_path: Path,
    mock: bool = False,
    force: bool = False,
    run_id: str | None = None,
    runs_root: Path = Path("runs"),
    model_names: list[str] | None = None,
    max_cost_usd: float | None = None,
    effort_values: list[str] | None = None,
    prompt_cache: bool = False,
    suite_config: SuiteConfig | None = None,
) -> str:
    assert_preflight_ok(
        suite_path,
        mock=mock,
        model_names=model_names,
        max_cost_usd=max_cost_usd,
        effort_values=effort_values,
        prompt_cache=prompt_cache,
        suite=suite_config,
    )
    suite = suite_config if suite_config is not None else load_suite(suite_path)
    all_models = load_models()
    models = selected_models(suite, all_models, mock, model_names=model_names, effort_values=effort_values)
    judge_model = selected_judge_model(suite, all_models, mock)
    run_id = run_id or make_run_id()
    store = RunStore(run_id, runs_root)
    write_run_metadata(
        store,
        suite_path,
        suite,
        models,
        mock,
        model_names=model_names,
        effort_values=effort_values,
        prompt_cache=prompt_cache,
    )
    sem = asyncio.Semaphore(suite.concurrency)

    async def run_one(task: TaskSpec, model: ModelSpec, repeat: int) -> None:
        request_task = task_for_request(task, prompt_cache=prompt_cache)
        rid = row_id(suite.name, request_task, model, repeat)
        if not force and store.has_row(rid):
            return
        async with sem:
            request_model = model_for_request(model, request_task, suite.timeout_s)
            provider = provider_for(request_model)
            completion = await generate_task(
                provider,
                request_task,
                request_model,
                suite.timeout_s,
                suite.max_retries,
                suite.retry_backoff_s,
            )
            score = await async_score_completion(
                request_task,
                completion,
                suite.timeout_s,
                judge_model=judge_model,
                max_retries=suite.max_retries,
                backoff_s=suite.retry_backoff_s,
            )
            if not completion.refused and looks_like_refusal(completion.text):
                completion.refused = True
            failure_mode = classify_failure(completion, score)
            judge_cost = float(score.details.get("judge_cost_usd") or 0.0)
            completion.raw = {**completion.raw, "score_details": score.details}
            artifact = save_artifact(store, rid, request_task, completion)
            store.save(
                rid,
                suite.name,
                request_task.id,
                request_task.track,
                model.name,
                model.id,
                model.provider,
                repeat,
                model.effort,
                completion,
                score,
                artifact,
                failure_mode=failure_mode,
                judge_cost_usd=judge_cost,
                task_fingerprint=task_fingerprint(request_task),
            )

    async def run_one_safe(task: TaskSpec, model: ModelSpec, repeat: int) -> None:
        try:
            await run_one(task, model, repeat)
        except Exception as exc:  # keep one bad row from cancelling the whole run
            rid = row_id(suite.name, task, model, repeat)
            completion = Completion(text="", error=f"runner error: {exception_message(exc)}")
            store.save(
                rid,
                suite.name,
                task.id,
                task.track,
                model.name,
                model.id,
                model.provider,
                repeat,
                model.effort,
                completion,
                ScoreResult(0.0, False, {"error": completion.error}),
                None,
                failure_mode="provider_error",
                task_fingerprint=task_fingerprint(task),
            )

    jobs = [
        run_one_safe(task, model, repeat)
        for task in suite.tasks
        for model in models
        for repeat in range(1, suite.repeats + 1)
    ]
    await asyncio.gather(*jobs)
    store.export_all()
    return run_id


async def run_suite_dict(
    data: dict,
    mock: bool = False,
    force: bool = False,
    run_id: str | None = None,
    runs_root: Path = Path("runs"),
    model_names: list[str] | None = None,
    max_cost_usd: float | None = None,
) -> str:
    """Run a suite built from an in-memory dict — no YAML file required.

    The entry point for CI callers (e.g. orgbrain generating adversarial prompt
    matrices programmatically). Validation is identical to YAML loading.
    """
    suite = load_suite_dict(data)
    return await run_suite(
        Path("<dict>"),
        mock=mock,
        force=force,
        run_id=run_id,
        runs_root=runs_root,
        model_names=model_names,
        max_cost_usd=max_cost_usd,
        suite_config=suite,
    )


async def _rescore_run_async(run_id: str, suite_path: Path, runs_root: Path = Path("runs")) -> int:
    suite = load_suite(suite_path)
    tasks = {task.id: task for task in suite.tasks}
    metadata_path = runs_root / run_id / "run.json"
    mock = False
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        mock = bool(metadata.get("mock"))
    all_models = load_models()
    judge_model = selected_judge_model(suite, all_models, mock)
    store = RunStore.open_existing(run_id, runs_root)
    changed = 0
    for row in store.rows():
        task = tasks.get(row["task_id"])
        if task is None:
            continue
        completion = store.read_completion(row)
        score = await async_score_completion(
            task,
            completion,
            suite.timeout_s,
            judge_model=judge_model,
            max_retries=suite.max_retries,
            backoff_s=suite.retry_backoff_s,
        )
        completion.raw = {**completion.raw, "score_details": score.details}
        raw_path = row.get("raw_path")
        if raw_path:
            Path(raw_path).write_text(json.dumps(completion.to_dict(), indent=2, default=str), encoding="utf-8")
        artifact = save_artifact(store, row["row_id"], task, completion)
        store.update_score(
            row["row_id"],
            score,
            artifact,
            failure_mode=classify_failure(completion, score),
            judge_cost_usd=float(score.details.get("judge_cost_usd") or 0.0),
        )
        changed += 1
    store.export_all()
    return changed


def rescore_run(run_id: str, suite_path: Path, runs_root: Path = Path("runs")) -> int:
    return asyncio.run(_rescore_run_async(run_id, suite_path, runs_root))
