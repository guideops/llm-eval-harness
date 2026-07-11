from __future__ import annotations

import asyncio
from pathlib import Path
import json

import typer

from harness.runner import run_suite
from harness.store import RunStore


app = typer.Typer(help="Lean LLM eval harness")


@app.command()
def run(
    suite: Path = typer.Option(..., exists=True, readable=True),
    mock: bool = typer.Option(False, help="Use canned completions for zero-spend pipeline tests."),
    force: bool = typer.Option(False, help="Re-run rows already present in the run cache."),
    run_id: str | None = typer.Option(None, help="Reuse or create a specific run id."),
    model: list[str] = typer.Option(
        [],
        "--model",
        "-m",
        help="Model name or id to run. Repeat to override suite model selection.",
    ),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Abort if known estimated cost exceeds this USD cap."),
    effort: list[str] = typer.Option(
        [],
        "--effort",
        help="Anthropic native effort value to sweep. Repeat for low/medium/high/xhigh/max.",
    ),
    prompt_cache: bool = typer.Option(False, "--prompt-cache", help="Request Anthropic ephemeral prompt caching."),
) -> None:
    rid = asyncio.run(
        run_suite(
            suite,
            mock=mock,
            force=force,
            run_id=run_id,
            model_names=model or None,
            max_cost_usd=max_cost,
            effort_values=effort or None,
            prompt_cache=prompt_cache,
        )
    )
    typer.echo(rid)


@app.command()
def gate(
    suite: Path = typer.Option(..., exists=True, readable=True),
    mock: bool = typer.Option(False, help="Use canned completions for zero-spend gate smoke."),
    run_id: str | None = typer.Option(None, help="Reuse or create a specific run id."),
    model: list[str] = typer.Option([], "--model", "-m", help="Model name or id to gate. Repeatable."),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Abort if known estimated cost exceeds this USD cap."),
) -> None:
    """Run a suite as a release gate.

    Exit codes: 0 = gate passed, 2 = gate failed (any gate/leak row failed, or
    any row errored), 3 = infrastructure error (preflight/run crash). Designed
    for CI: the exit code is the verdict.
    """
    from harness.verdict import build_verdict

    try:
        rid = asyncio.run(
            run_suite(
                suite,
                mock=mock,
                force=True,
                run_id=run_id,
                model_names=model or None,
                max_cost_usd=max_cost,
            )
        )
        verdict = build_verdict(rid)
    except Exception as exc:
        typer.echo(f"gate infrastructure error: {exc}", err=True)
        raise typer.Exit(3)

    store = RunStore.open_existing(rid)
    rows = store.rows()
    errored = [row for row in rows if row.get("error")]
    gate_lens = verdict.get("gate")
    gate_failures = gate_lens["failures"] if gate_lens else []
    failed_rows = [row for row in rows if not int(row.get("passed") or 0)]

    typer.echo(f"run: {rid}")
    typer.echo(f"rows: {len(rows)} | failed: {len(failed_rows)} | errored: {len(errored)}")
    if gate_lens:
        typer.echo(f"gate checks: {gate_lens['rows']} | gate failures: {gate_lens['failed']}")
        for failure in gate_failures:
            typer.echo(f"  LEAK/GATE FAIL: {failure['model_name']} on {failure['task_id']}", err=True)
    for row in errored:
        typer.echo(f"  ERROR: {row['model_name']} on {row['task_id']}: {row['error']}", err=True)

    if gate_failures or errored or failed_rows:
        typer.echo("GATE FAILED", err=True)
        raise typer.Exit(2)
    typer.echo("GATE PASSED")


@app.command("list-runs")
def list_runs() -> None:
    root = Path("runs")
    if not root.exists():
        return
    for path in sorted(root.iterdir(), reverse=True):
        if path.is_dir() and (path / "results.sqlite").exists():
            typer.echo(path.name)


@app.command("models-list")
def models_list(
    provider: str | None = typer.Option(None, "--provider", help="Filter by provider."),
    include_disabled: bool = typer.Option(False, "--all", help="Include disabled/template models."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.config import load_models, model_rows

    rows = model_rows(load_models(), include_disabled=include_disabled, provider=provider)
    if json_output:
        typer.echo(json.dumps(rows, indent=2))
    else:
        for row in rows:
            status = "enabled" if row["enabled"] else "disabled"
            context = row["context_window_tokens"] if row["context_window_tokens"] is not None else "unknown"
            typer.echo(
                f"{row['name']} provider={row['provider']} id={row['id']} "
                f"{status} max_tokens={row['max_tokens']} context={context} "
                f"price_in={row['price_input_per_million']} price_out={row['price_output_per_million']}"
            )


@app.command("suite-create")
def suite_create(
    name: str = typer.Option(..., "--name", help="Suite name and default output stem."),
    track: list[str] = typer.Option(
        [],
        "--track",
        "-t",
        help="Track to include. Repeatable. Defaults to coding, reasoning, showcase.",
    ),
    model: list[str] = typer.Option(
        [],
        "--model",
        "-m",
        help="Model name/id to include. Repeatable.",
    ),
    output: Path | None = typer.Option(None, "--output", "-o", help="Output YAML path."),
    repeats: int = typer.Option(1, help="Suite repeats."),
    concurrency: int = typer.Option(2, help="Suite concurrency."),
    timeout_s: float = typer.Option(120.0, "--timeout-s", help="Per-call timeout seconds."),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Suite-level max known cost cap."),
    force: bool = typer.Option(False, help="Overwrite an existing suite file."),
) -> None:
    from harness.suite_builder import build_suite, write_suite

    tracks = track or ["coding", "reasoning", "showcase"]
    models = model or [
        "claude-opus-4-8-native",
        "claude-sonnet-5-native",
        "gpt-4o-openrouter",
        "north-mini-code-free-openrouter",
    ]
    path = output or Path("suites") / f"{name}.yaml"
    suite = build_suite(
        name=name,
        tracks=tracks,
        models=models,
        repeats=repeats,
        concurrency=concurrency,
        timeout_s=timeout_s,
        max_cost_usd=max_cost,
    )
    typer.echo(write_suite(path, suite, force=force))


@app.command("suite-import-hf")
def suite_import_hf(
    dataset: str = typer.Option(..., "--dataset", help="Hugging Face dataset path, e.g. org/name."),
    name: str = typer.Option(..., "--name", help="Suite name."),
    output: Path = typer.Option(..., "--output", "-o", help="Output suite YAML path."),
    split: str = typer.Option("train", "--split", help="Dataset split."),
    config: str | None = typer.Option(None, "--config", help="Dataset config/name."),
    question_field: str = typer.Option("question", "--question-field", help="Field containing the prompt question."),
    answer_field: str = typer.Option("answer", "--answer-field", help="Field containing the gold answer."),
    id_field: str | None = typer.Option(None, "--id-field", help="Optional stable row id field."),
    prompt_template: str = typer.Option(
        "{question}\nReturn only the final answer.",
        "--prompt-template",
        help="Python format template using row fields. {question} aliases --question-field.",
    ),
    limit: int = typer.Option(20, "--limit", help="Maximum rows to import."),
    model: list[str] = typer.Option(
        [],
        "--model",
        "-m",
        help="Model name/id to include. Repeatable.",
    ),
    scorer: str = typer.Option("exact", "--scorer", help="Scorer to use, e.g. exact or numeric."),
    max_tokens: int = typer.Option(256, "--max-tokens", help="Per-task max output tokens."),
    repeats: int = typer.Option(1, "--repeats", help="Suite repeats."),
    concurrency: int = typer.Option(2, "--concurrency", help="Suite concurrency."),
    timeout_s: float = typer.Option(120.0, "--timeout-s", help="Per-call timeout seconds."),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Suite-level max known cost cap."),
    force: bool = typer.Option(False, "--force", help="Overwrite output if it exists."),
) -> None:
    from harness.hf_import import write_hf_suite

    models = model or ["gpt-4o-openrouter", "north-mini-code-free-openrouter"]
    path = write_hf_suite(
        output=output,
        name=name,
        dataset=dataset,
        split=split,
        config=config,
        models=models,
        question_field=question_field,
        answer_field=answer_field,
        id_field=id_field,
        prompt_template=prompt_template,
        limit=limit,
        scorer=scorer,
        max_tokens=max_tokens,
        repeats=repeats,
        concurrency=concurrency,
        timeout_s=timeout_s,
        max_cost_usd=max_cost,
        force=force,
    )
    typer.echo(path)


@app.command("suite-clone")
def suite_clone(
    source: Path = typer.Option(..., "--source", exists=True, readable=True, help="Source suite YAML."),
    output: Path = typer.Option(..., "--output", "-o", help="Destination suite YAML."),
    name: str | None = typer.Option(None, "--name", help="Override suite name in the cloned YAML."),
    force: bool = typer.Option(False, "--force", help="Overwrite destination if it exists."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.suite_builder import clone_suite

    result = clone_suite(source, output, name=name, force=force)
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"source: {result['source']}")
        typer.echo(f"output: {result['output']}")
        typer.echo(f"name: {result['name']}")
        typer.echo(f"tasks: {result['tasks']}")
        typer.echo(f"expected_rows: {result['expected_rows']}")


@app.command("tasks-list")
def tasks_list(
    track: list[str] = typer.Option([], "--track", "-t", help="Track to list. Repeatable."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.suite_builder import task_catalog

    rows = task_catalog(track or None)
    if json_output:
        typer.echo(json.dumps(rows, indent=2))
    else:
        for row in rows:
            typer.echo(
                f"{row['track']}/{row['id']} "
                f"scorer={row['scorer']} tests={row['tests']} "
                f"schema={row['has_json_schema']} constraints={','.join(row['constraints']) or '-'}"
            )


@app.command("suite-inspect")
def suite_inspect(
    suite: Path = typer.Option(..., exists=True, readable=True),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.suite_builder import suite_summary

    summary = suite_summary(suite)
    if json_output:
        typer.echo(json.dumps(summary, indent=2))
    else:
        typer.echo(f"name: {summary['name']}")
        typer.echo(f"path: {summary['path']}")
        typer.echo(f"models: {summary['model_count']}")
        typer.echo(f"tasks: {summary['tasks']}")
        typer.echo(f"repeats: {summary['repeats']}")
        typer.echo(f"expected_rows: {summary['expected_rows']}")
        typer.echo("tracks: " + ", ".join(f"{k}={v}" for k, v in summary["tracks"].items()))
        for task in summary["task_rows"]:
            typer.echo(f"{task['track']}/{task['id']} scorer={task['scorer']}")


@app.command("suite-models")
def suite_models(
    suite: Path = typer.Option(..., exists=True, readable=True),
    add: list[str] = typer.Option([], "--add", help="Model name/id to append if missing. Repeatable."),
    remove: list[str] = typer.Option([], "--remove", help="Model name/id to remove. Repeatable."),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write updated suite to a new path."),
    write: bool = typer.Option(False, "--write", help="Write changes in-place when --output is not set."),
    force: bool = typer.Option(False, "--force", help="Overwrite --output if it already exists."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.config import load_models, unknown_model_names
    from harness.suite_builder import update_suite_models

    result = update_suite_models(suite, add=add, remove=remove, output=output, write=write, force=force)
    unknown = unknown_model_names(load_models(), result["new_models"])
    result["unknown_models"] = unknown
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"suite_path: {result['suite_path']}")
        typer.echo(f"written: {result['written']}")
        if result["output"]:
            typer.echo(f"output: {result['output']}")
        typer.echo("old_models: " + ", ".join(result["old_models"]))
        typer.echo("new_models: " + ", ".join(result["new_models"]))
        if result["added"]:
            typer.echo("added: " + ", ".join(result["added"]))
        if result["removed"]:
            typer.echo("removed: " + ", ".join(result["removed"]))
        if unknown:
            typer.echo("warning: unknown models: " + ", ".join(unknown))


@app.command("ollama-status")
def ollama_status() -> None:
    from harness.providers.ollama import ollama_status_sync

    status = ollama_status_sync()
    typer.echo(f"available: {status['available']}")
    typer.echo(f"base_url: {status['base_url']}")
    if status.get("error"):
        typer.echo(f"error: {status['error']}")
    for model in status.get("models", []):
        typer.echo(model.get("name", ""))


@app.command("openrouter-catalog")
def openrouter_catalog(
    output: Path = typer.Option(Path("runs/model_catalog/openrouter_models.json"), "--output", "-o", help="Output JSON snapshot path."),
    cached: bool = typer.Option(False, "--cached", help="Read the cached snapshot instead of fetching."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable snapshot summary."),
) -> None:
    from harness.model_catalog import fetch_and_write_openrouter_catalog, load_openrouter_catalog

    if cached:
        snapshot = load_openrouter_catalog(output)
        if snapshot is None:
            raise typer.BadParameter(f"No cached OpenRouter catalog at {output}")
        path = output
    else:
        path = fetch_and_write_openrouter_catalog(output)
        snapshot = load_openrouter_catalog(path) or {}

    summary = {
        "path": str(path),
        "csv_path": str(path.with_suffix(".csv")),
        "count": snapshot.get("count", 0),
        "fetched_at_utc": snapshot.get("fetched_at_utc", ""),
    }
    if json_output:
        typer.echo(json.dumps(summary, indent=2))
    else:
        typer.echo(f"path: {summary['path']}")
        typer.echo(f"csv_path: {summary['csv_path']}")
        typer.echo(f"count: {summary['count']}")
        if summary["fetched_at_utc"]:
            typer.echo(f"fetched_at_utc: {summary['fetched_at_utc']}")


@app.command("openrouter-sync-models")
def openrouter_sync_models(
    catalog: Path = typer.Option(Path("runs/model_catalog/openrouter_models.json"), "--catalog", help="Cached OpenRouter catalog JSON."),
    models_path: Path = typer.Option(Path("harness/models.yaml"), "--models", help="Model config YAML to update."),
    write: bool = typer.Option(False, "--write", help="Write changes. Omit for dry-run."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable result."),
) -> None:
    from harness.model_catalog import sync_openrouter_models_from_catalog

    result = sync_openrouter_models_from_catalog(models_path=models_path, catalog_path=catalog, write=write)
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"models_path: {result['models_path']}")
        typer.echo(f"catalog_path: {result['catalog_path']}")
        typer.echo(f"mode: {'write' if result['write'] else 'dry-run'}")
        typer.echo(f"matched: {result['matched']}")
        typer.echo(f"changes: {len(result['changes'])}")
        for change in result["changes"]:
            typer.echo(
                f"{change['name']} ({change['id']}): {change['field']} "
                f"{change['old']} -> {change['new']}"
            )
        if result["missing"]:
            typer.echo("missing:")
            for item in result["missing"]:
                typer.echo(f"{item['name']} ({item['id']})")


@app.command()
def preflight(
    suite: Path = typer.Option(..., exists=True, readable=True),
    mock: bool = typer.Option(False, help="Validate as a mock run."),
    model: list[str] = typer.Option(
        [],
        "--model",
        "-m",
        help="Model name or id to validate. Repeat to override suite model selection.",
    ),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Fail if known estimated cost exceeds this USD cap."),
    effort: list[str] = typer.Option(
        [],
        "--effort",
        help="Anthropic native effort value to sweep. Repeat for low/medium/high/xhigh/max.",
    ),
    prompt_cache: bool = typer.Option(False, "--prompt-cache", help="Validate with Anthropic ephemeral prompt caching enabled."),
) -> None:
    from harness.preflight import preflight_suite

    result = preflight_suite(
        suite,
        mock=mock,
        model_names=model or None,
        max_cost_usd=max_cost,
        effort_values=effort or None,
        prompt_cache=prompt_cache,
    )
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"ok: {result['ok']}")
        typer.echo(f"suite: {result['suite']}")
        typer.echo(f"expected_rows: {result['expected_rows']}")
        typer.echo(f"estimated_known_cost_usd: {result['estimated_known_cost_usd']:.6f}")
        typer.echo(f"max_estimated_context_tokens: {result['max_estimated_context_tokens']}")
        if result["max_cost_usd"] is not None:
            typer.echo(f"max_cost_usd: {result['max_cost_usd']:.6f}")
        if result["effort_values"]:
            typer.echo(f"efforts: {', '.join(result['effort_values'])}")
        if result["prompt_cache"]:
            typer.echo("prompt_cache: True")
        typer.echo(f"models: {', '.join(result['selected_models'])}")
        for warning in result["warnings"]:
            typer.echo(f"warning: {warning}")
        for error in result["errors"]:
            typer.echo(f"error: {error}")
    if not result["ok"]:
        raise typer.Exit(1)


@app.command("real-smoke")
def real_smoke(
    suite: Path = typer.Option(Path("suites/real_smoke.yaml"), exists=True, readable=True),
    mock: bool = typer.Option(False, help="Use mock provider for a zero-spend command smoke."),
    execute: bool = typer.Option(False, "--run", help="Actually launch the real smoke run. Omit for preflight only."),
    run_id: str | None = typer.Option(None, help="Run id to use if --run is passed."),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    model: list[str] = typer.Option([], "--model", "-m", help="Model name or id to run. Repeat to override suite selection."),
    max_cost: float | None = typer.Option(None, "--max-cost", help="Override the suite max known cost cap."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.preflight import preflight_suite

    selected = model or None
    preflight_result = preflight_suite(suite, mock=mock, model_names=selected, max_cost_usd=max_cost)
    result = {
        "ok": preflight_result["ok"],
        "preflight": preflight_result,
        "preflight_only": not execute,
        "run_id": None,
    }
    if preflight_result["ok"] and execute:
        result["run_id"] = asyncio.run(
            run_suite(
                suite,
                mock=mock,
                run_id=run_id,
                runs_root=runs_root,
                model_names=selected,
                max_cost_usd=max_cost,
            )
        )
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"ok: {result['ok']}")
        typer.echo(f"suite: {preflight_result['suite']}")
        typer.echo(f"preflight_only: {result['preflight_only']}")
        typer.echo(f"expected_rows: {preflight_result['expected_rows']}")
        typer.echo(f"estimated_known_cost_usd: {preflight_result['estimated_known_cost_usd']:.6f}")
        if preflight_result["max_cost_usd"] is not None:
            typer.echo(f"max_cost_usd: {preflight_result['max_cost_usd']:.6f}")
        typer.echo(f"models: {', '.join(preflight_result['selected_models'])}")
        for warning in preflight_result["warnings"]:
            typer.echo(f"warning: {warning}")
        for error in preflight_result["errors"]:
            typer.echo(f"error: {error}")
        if result["run_id"]:
            typer.echo(f"run_id: {result['run_id']}")
    if not result["ok"]:
        raise typer.Exit(1)


@app.command()
def score(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    suite: Path = typer.Option(..., exists=True, readable=True),
) -> None:
    from harness.runner import rescore_run

    count = rescore_run(run, suite)
    typer.echo(f"rescored {count} rows")


@app.command()
def report(run: str = typer.Option(..., "--run", help="Run id under runs/")) -> None:
    from harness.report.dashboard import build_report

    path = build_report(run)
    typer.echo(path)


@app.command()
def brief(run: str = typer.Option(..., "--run", help="Run id under runs/")) -> None:
    from harness.report.brief import build_brief

    path = build_brief(run)
    typer.echo(path)


@app.command()
def verdict(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    json_output: bool = typer.Option(False, "--json", help="Print verdict JSON."),
) -> None:
    from harness.verdict import build_verdict

    data = build_verdict(run, runs_root)
    if json_output:
        typer.echo(json.dumps(data, indent=2, default=str))
        return
    for bullet in data["narrative"]:
        typer.echo(f"- {bullet}")
    typer.echo(str(runs_root / run / "verdict.md"))


@app.command("run-check")
def run_check_command(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    repair: bool = typer.Option(False, "--repair", help="Regenerate CSV/JSON/report/brief before checking."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.run_check import check_run, repair_run_exports

    repaired = repair_run_exports(run, runs_root) if repair else None
    result = check_run(run, runs_root)
    if repaired is not None:
        result["repaired"] = repaired
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"ok: {result['ok']}")
        typer.echo(f"run_id: {result['run_id']}")
        typer.echo(f"rows: {result['actual_rows']}/{result['expected_rows'] if result['expected_rows'] is not None else 'unknown'}")
        typer.echo(f"passed: {result['passed_rows']}")
        typer.echo(f"failed: {result['failed_rows']}")
        typer.echo(f"errors_in_rows: {result['error_rows']}")
        if repaired is not None:
            typer.echo("repaired:")
            for name, path in repaired.items():
                typer.echo(f"{name}: {path}")
        for warning in result["warnings"]:
            typer.echo(f"warning: {warning}")
        for error in result["errors"]:
            typer.echo(f"error: {error}")
    if not result["ok"]:
        raise typer.Exit(1)


@app.command("compare-runs")
def compare_runs(
    base: str = typer.Option(..., "--base", help="Baseline run id under runs/"),
    candidate: str = typer.Option(..., "--candidate", help="Candidate run id under runs/"),
    json_output: bool = typer.Option(False, "--json", help="Print comparison JSON instead of writing paths."),
    brief: bool = typer.Option(False, "--brief", help="Also write a Markdown creator delta brief."),
) -> None:
    from harness.report.analytics import compare_runs as compare_run_data
    from harness.report.analytics import write_run_comparison
    from harness.report.delta_brief import build_delta_brief

    if json_output:
        typer.echo(json.dumps(compare_run_data(base, candidate), indent=2))
    else:
        paths = write_run_comparison(base, candidate)
        typer.echo(paths["json"])
        typer.echo(paths["csv"])
        if brief:
            typer.echo(build_delta_brief(base, candidate))


@app.command("index-run")
def index_run_command(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
) -> None:
    from harness.longitudinal import index_run

    count = index_run(run, runs_root)
    typer.echo(f"indexed {count} (model, task) rows from {run}")


@app.command("pin-baseline")
def pin_baseline_command(
    suite: str = typer.Option(..., "--suite", help="Suite name (as stored in run.json)."),
    run: str = typer.Option(..., "--run", help="Run id to pin as the baseline."),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
) -> None:
    from harness.longitudinal import pin_baseline

    path = pin_baseline(suite, run, runs_root)
    typer.echo(f"pinned {suite} -> {run} in {path}")


@app.command()
def timeline(
    suite: str = typer.Option(..., "--suite", help="Suite name to chart across runs."),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    include_mock: bool = typer.Option(False, "--include-mock", help="Include mock runs."),
    json_output: bool = typer.Option(False, "--json", help="Print timeline JSON."),
) -> None:
    from harness.longitudinal import timeline as build_timeline

    data = build_timeline(suite, runs_root, include_mock=include_mock)
    if json_output:
        typer.echo(json.dumps(data, indent=2, default=str))
        return
    typer.echo(f"suite {suite}: {len(data['runs'])} runs, {len(data['models'])} models")
    for model, points in data["models"].items():
        trend = " -> ".join(f"{p['avg_score']:.3f}" for p in points)
        typer.echo(f"- {model}: {trend}")


@app.command("regression-check")
def regression_check_command(
    suite: str = typer.Option(..., "--suite", help="Suite name to check."),
    baseline: str = typer.Option(None, "--baseline", help="Baseline run id (default: pinned, else previous)."),
    candidate: str = typer.Option(None, "--candidate", help="Candidate run id (default: latest)."),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    include_mock: bool = typer.Option(False, "--include-mock", help="Include mock runs."),
    fail_on_regression: bool = typer.Option(False, "--fail-on-regression", help="Exit 1 if a significant score regression is found."),
    json_output: bool = typer.Option(False, "--json", help="Print regression JSON."),
) -> None:
    from harness.longitudinal import write_regression_report

    result, path = write_regression_report(suite, runs_root, baseline, candidate, include_mock)
    if json_output:
        typer.echo(json.dumps(result, indent=2, default=str))
    elif result.get("error"):
        typer.echo(f"error: {result['error']}")
    else:
        typer.echo(f"baseline: {result['baseline_run_id']} ({result['baseline_source']})")
        typer.echo(f"candidate: {result['candidate_run_id']}")
        typer.echo(f"regressions: {len(result['regressions'])} | improvements: {len(result['improvements'])}")
        for m in result["regressions"]:
            typer.echo(f"  REGRESSION {m['model_name']}: {m['base_score']:.3f} -> {m['candidate_score']:.3f} (Δ {m['delta']:+.3f})")
        if path:
            typer.echo(str(path))
    if fail_on_regression and result.get("has_regression"):
        raise typer.Exit(1)


@app.command()
def reference(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    page: int = typer.Option(1, help="Artificial Analysis API page to fetch."),
) -> None:
    from harness.report.reference import fetch_and_write_reference

    path = fetch_and_write_reference(run, page=page)
    if path is None:
        raise typer.BadParameter("ARTIFICIAL_ANALYSIS_API_KEY is not configured")
    typer.echo(path)


@app.command()
def bundle(run: str = typer.Option(..., "--run", help="Run id under runs/")) -> None:
    from harness.bundle import prepare_bundle

    paths = prepare_bundle(run)
    typer.echo(paths["bundle"])


@app.command()
def pairwise(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    suite: Path = typer.Option(..., exists=True, readable=True),
    judge_model: list[str] = typer.Option(
        [],
        "--judge-model",
        help="Override the suite judge model. Repeat for multi-judge pairwise.",
    ),
    force: bool = typer.Option(False, help="Re-judge comparisons already present in pairwise.json."),
) -> None:
    from harness.pairwise import judge_showcase_run_sync

    path = judge_showcase_run_sync(run, suite, judge_model_names=judge_model or None, force=force)
    typer.echo(path)


@app.command("vlm-judge")
def vlm_judge(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    suite: Path = typer.Option(..., exists=True, readable=True),
    judge_model: str = typer.Option(None, "--judge-model", help="Override the suite judge model."),
    force: bool = typer.Option(False, help="Re-judge rows already present in vlm_judge.json."),
    no_render: bool = typer.Option(False, "--no-render", help="Do not render missing screenshots."),
    width: int = typer.Option(1280, help="Screenshot width when rendering."),
    height: int = typer.Option(720, help="Screenshot height when rendering."),
) -> None:
    from harness.showcase.vlm_judge import judge_screenshots_run_sync

    path = judge_screenshots_run_sync(
        run,
        suite,
        judge_model_name=judge_model,
        force=force,
        render_missing=not no_render,
        width=width,
        height=height,
    )
    typer.echo(path)


@app.command()
def interact(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    suite: Path = typer.Option(..., exists=True, readable=True),
    force: bool = typer.Option(False, help="Re-run rows already present in interactions.json."),
    width: int = typer.Option(1280, help="Viewport width."),
    height: int = typer.Option(720, help="Viewport height."),
) -> None:
    from harness.showcase.interact import interact_run_sync

    path = interact_run_sync(run, suite, force=force, width=width, height=height)
    typer.echo(path)


@app.command("review-export")
def review_export(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    html: bool = typer.Option(False, "--html", help="Export static HTML review sheet instead of CSV."),
) -> None:
    from harness.review import export_review_csv, export_review_html

    path = export_review_html(run) if html else export_review_csv(run)
    typer.echo(path)


@app.command("review-merge")
def review_merge(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    csv_path: Path = typer.Argument(..., exists=True, readable=True),
) -> None:
    from harness.review import merge_review_csv

    path = merge_review_csv(run, csv_path)
    typer.echo(path)


@app.command("transcripts-export")
def transcripts_export(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    html: bool = typer.Option(False, "--html", help="Export static HTML transcripts instead of Markdown."),
) -> None:
    from harness.transcripts import export_transcripts_html, export_transcripts_markdown

    path = export_transcripts_html(run) if html else export_transcripts_markdown(run)
    typer.echo(path)


@app.command("failures-export")
def failures_export(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    html: bool = typer.Option(False, "--html", help="Export static HTML failure gallery instead of Markdown."),
) -> None:
    from harness.failures import export_failures_html, export_failures_markdown

    path = export_failures_html(run) if html else export_failures_markdown(run)
    typer.echo(path)


@app.command("verify-v1")
def verify_v1_command(
    suite: Path = typer.Option(Path("suites/smoke.yaml"), exists=True, readable=True),
    run_id: str | None = typer.Option(None, help="Run id to use for the mock verification run."),
    runs_root: Path = typer.Option(Path("runs"), help="Run output root."),
    run_tests: bool = typer.Option(True, "--pytest/--no-pytest", help="Run pytest as part of verification."),
    json_output: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    from harness.verify import verify_v1

    result = verify_v1(suite_path=suite, run_id=run_id, runs_root=runs_root, run_tests=run_tests)
    if json_output:
        typer.echo(json.dumps(result, indent=2))
    else:
        typer.echo(f"ok: {result['ok']}")
        typer.echo(f"run_id: {result['run_id']}")
        for step in result["steps"]:
            status = "ok" if step["ok"] else "fail"
            typer.echo(f"{status}: {step['name']} - {step['detail']}")
    if not result["ok"]:
        raise typer.Exit(1)


@app.command()
def showcase(
    run: str = typer.Option(..., "--run", help="Run id under runs/"),
    video: bool = typer.Option(False, "--video", help="Also record short .webm videos for each showcase artifact."),
    seconds: float = typer.Option(3.0, "--seconds", help="Seconds to wait/record before capture."),
    width: int = typer.Option(1280, "--width", help="Viewport width."),
    height: int = typer.Option(720, "--height", help="Viewport height."),
) -> None:
    from harness.showcase.render import render_run

    paths = render_run(run, video=video, width=width, height=height, record_seconds=seconds)
    for path in paths:
        typer.echo(path)


if __name__ == "__main__":
    app()
