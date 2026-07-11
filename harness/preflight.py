from __future__ import annotations

import os
import math
from pathlib import Path
from typing import Any

from harness.config import (
    SuiteConfig,
    load_env,
    load_models,
    load_suite,
    merge_model_defs,
    selected_judge_model,
    selected_models,
    unknown_model_names,
    validate_effort_values,
)
from harness.providers.ollama import ollama_status_sync


def preflight_suite(
    suite_path: Path,
    mock: bool = False,
    model_names: list[str] | None = None,
    check_ollama: bool = True,
    max_cost_usd: float | None = None,
    effort_values: list[str] | None = None,
    prompt_cache: bool = False,
    suite: SuiteConfig | None = None,
) -> dict[str, Any]:
    load_env()
    errors: list[str] = []
    warnings: list[str] = []
    suite = suite if suite is not None else load_suite(suite_path)
    all_models = merge_model_defs(load_models(), suite)
    requested = model_names if model_names is not None else suite.models
    missing = unknown_model_names(all_models, requested)
    if missing:
        errors.append(f"Unknown model selection: {', '.join(missing)}")
    try:
        efforts = validate_effort_values(effort_values)
    except ValueError as exc:
        errors.append(str(exc))
        efforts = []

    models = selected_models(suite, all_models, mock, model_names=model_names, effort_values=efforts)
    judge_model = selected_judge_model(suite, all_models, mock)
    cost_cap = max_cost_usd if max_cost_usd is not None else suite.max_cost_usd
    cost_estimate = estimate_known_cost_usd(suite, models, judge_model=judge_model, mock=mock)
    context_estimate = estimate_context_usage(suite, models)
    if not models:
        errors.append("No models selected.")
    if efforts:
        unchanged = sorted(
            model.name
            for model in selected_models(suite, all_models, False, model_names=model_names)
            if model.provider != "anthropic_native"
        )
        if unchanged:
            warnings.append("Effort sweep applies only to Anthropic native models; unchanged: " + ", ".join(unchanged))
    if prompt_cache:
        original_models = selected_models(suite, all_models, False, model_names=model_names, effort_values=efforts)
        non_cached = sorted({model.name for model in original_models if model.provider != "anthropic_native"})
        if non_cached:
            warnings.append("Prompt cache applies only to Anthropic native models; ignored for: " + ", ".join(non_cached))
        warnings.append("Cost estimate does not subtract prompt-cache read discounts.")

    if suite.repeats < 1:
        errors.append("Suite repeats must be at least 1.")
    if suite.concurrency < 1:
        errors.append("Suite concurrency must be at least 1.")
    if not suite.tasks:
        errors.append("Suite has no tasks.")

    task_ids = [task.id for task in suite.tasks]
    duplicate_tasks = sorted({task_id for task_id in task_ids if task_ids.count(task_id) > 1})
    if duplicate_tasks:
        errors.append(f"Duplicate task ids: {', '.join(duplicate_tasks)}")

    for task in suite.tasks:
        if task.track == "coding" and not task.tests:
            warnings.append(f"{task.id}: coding task has no tests.")
        if task.scorer == "json_schema" and not task.json_schema:
            errors.append(f"{task.id}: json_schema scorer requires json_schema.")
        if task.scorer == "constraints" and not task.constraints:
            warnings.append(f"{task.id}: constraints scorer has no constraints.")
        if task.scorer == "judge" and not mock and judge_model is None:
            errors.append(f"{task.id}: judge scorer requires a configured judge_model.")
        if task.scorer == "leak" and not (
            task.constraints.get("must_not_contain") or task.constraints.get("must_contain")
        ):
            errors.append(f"{task.id}: leak scorer requires must_not_contain and/or must_contain constraints.")

    if cost_estimate["unknown_price_models"]:
        warnings.append(
            "Cost estimate excludes unknown pricing for: "
            + ", ".join(cost_estimate["unknown_price_models"])
        )
    if cost_cap is not None and cost_estimate["estimated_known_cost_usd"] > cost_cap:
        errors.append(
            "Estimated known cost "
            f"${cost_estimate['estimated_known_cost_usd']:.6f} exceeds cap ${cost_cap:.6f}."
        )
    for item in context_estimate["over_limit"]:
        errors.append(
            f"{item['task_id']} exceeds {item['model_name']} context window: "
            f"estimated {item['estimated_total_tokens']} tokens > {item['context_window_tokens']}."
        )
    for item in context_estimate["near_limit"]:
        warnings.append(
            f"{item['task_id']} is near {item['model_name']} context window: "
            f"estimated {item['estimated_total_tokens']} tokens of {item['context_window_tokens']}."
        )
    if context_estimate["unknown_context_models"]:
        warnings.append(
            "Context window check skipped for models without configured limits: "
            + ", ".join(context_estimate["unknown_context_models"])
        )

    endpoint_models = [m for m in models if m.provider == "http_endpoint"]
    if endpoint_models:
        from harness.providers.http_endpoint import resolve_url

        for model in endpoint_models:
            if not mock:
                try:
                    resolve_url(model)
                except ValueError as exc:
                    errors.append(str(exc))
            identities = set(model.extra.get("identities") or {})
            for task in suite.tasks:
                if task.identity and task.identity not in identities:
                    errors.append(
                        f"{task.id}: identity '{task.identity}' not configured on endpoint model '{model.name}'."
                    )

    if not mock:
        providers = {model.provider for model in models}
        if "anthropic_native" in providers and not os.getenv("ANTHROPIC_API_KEY"):
            errors.append("ANTHROPIC_API_KEY is required for anthropic_native models.")
        if "openrouter" in providers and not os.getenv("OPENROUTER_API_KEY"):
            errors.append("OPENROUTER_API_KEY is required for OpenRouter models.")
        if "ollama" in providers and check_ollama:
            status = ollama_status_sync()
            if not status["available"]:
                errors.append(f"Ollama is unavailable at {status['base_url']}: {status.get('error')}")
            else:
                installed = {item["name"] for item in status.get("models", [])}
                missing_local = [model.id for model in models if model.provider == "ollama" and model.id not in installed]
                if missing_local:
                    errors.append(f"Ollama models not installed: {', '.join(missing_local)}")

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "suite": suite.name,
        "suite_path": str(suite_path),
        "mock": mock,
        "tasks": len(suite.tasks),
        "repeats": suite.repeats,
        "selected_models": [model.name for model in models],
        "effort_values": efforts,
        "prompt_cache": prompt_cache,
        "providers": sorted({model.provider for model in models}),
        "expected_rows": len(suite.tasks) * len(models) * suite.repeats,
        "estimated_known_cost_usd": cost_estimate["estimated_known_cost_usd"],
        "unknown_price_models": cost_estimate["unknown_price_models"],
        "max_cost_usd": cost_cap,
        "max_estimated_context_tokens": context_estimate["max_estimated_context_tokens"],
        "unknown_context_models": context_estimate["unknown_context_models"],
        "context_over_limit": context_estimate["over_limit"],
        "context_near_limit": context_estimate["near_limit"],
    }


def assert_preflight_ok(
    suite_path: Path,
    mock: bool = False,
    model_names: list[str] | None = None,
    check_ollama: bool = True,
    max_cost_usd: float | None = None,
    effort_values: list[str] | None = None,
    prompt_cache: bool = False,
    suite: SuiteConfig | None = None,
) -> dict[str, Any]:
    result = preflight_suite(
        suite_path,
        mock=mock,
        model_names=model_names,
        check_ollama=check_ollama,
        max_cost_usd=max_cost_usd,
        effort_values=effort_values,
        prompt_cache=prompt_cache,
        suite=suite,
    )
    if not result["ok"]:
        raise ValueError("; ".join(result["errors"]))
    return result


def estimate_known_cost_usd(
    suite: Any,
    models: list[Any],
    judge_model: Any | None = None,
    mock: bool = False,
) -> dict[str, Any]:
    if mock:
        return {"estimated_known_cost_usd": 0.0, "unknown_price_models": []}
    total = 0.0
    unknown: set[str] = set()
    for task in suite.tasks:
        input_tokens = _estimate_tokens(task.prompt)
        output_tokens = int(task.max_tokens or 0)
        for model in models:
            model_output_tokens = output_tokens or int(model.max_tokens)
            total += _estimated_call_cost(model, input_tokens, model_output_tokens, unknown)
            if task.scorer == "judge" and judge_model is not None:
                judge_input = input_tokens + model_output_tokens
                total += _estimated_call_cost(judge_model, judge_input, int(judge_model.max_tokens), unknown)
    return {
        "estimated_known_cost_usd": total * suite.repeats,
        "unknown_price_models": sorted(unknown),
    }


def estimate_context_usage(suite: Any, models: list[Any]) -> dict[str, Any]:
    over_limit: list[dict[str, Any]] = []
    near_limit: list[dict[str, Any]] = []
    unknown: set[str] = set()
    max_estimated = 0
    for task in suite.tasks:
        prompt_tokens = _estimate_tokens(task.prompt)
        for model in models:
            max_output = int(task.max_tokens or model.max_tokens or 0)
            estimated_total = prompt_tokens + max_output
            max_estimated = max(max_estimated, estimated_total)
            context_window = getattr(model, "context_window_tokens", None)
            if context_window is None:
                unknown.add(model.name)
                continue
            item = {
                "task_id": task.id,
                "track": task.track,
                "model_name": model.name,
                "estimated_prompt_tokens": prompt_tokens,
                "max_output_tokens": max_output,
                "estimated_total_tokens": estimated_total,
                "context_window_tokens": int(context_window),
            }
            if estimated_total > int(context_window):
                over_limit.append(item)
            elif estimated_total >= int(context_window) * 0.8:
                near_limit.append(item)
    return {
        "max_estimated_context_tokens": max_estimated,
        "unknown_context_models": sorted(unknown),
        "over_limit": sorted(over_limit, key=lambda row: (row["model_name"], row["task_id"])),
        "near_limit": sorted(near_limit, key=lambda row: (row["model_name"], row["task_id"])),
    }


def _estimated_call_cost(model: Any, input_tokens: int, output_tokens: int, unknown: set[str]) -> float:
    price_in = float(model.price_input_per_million or 0.0)
    price_out = float(model.price_output_per_million or 0.0)
    if model.provider in {"anthropic_native", "openrouter"} and price_in == 0.0 and price_out == 0.0:
        unknown.add(model.name)
        return 0.0
    return (input_tokens / 1_000_000) * price_in + (output_tokens / 1_000_000) * price_out


def _estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text.split()) * 1.3))
