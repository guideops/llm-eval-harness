from __future__ import annotations

import asyncio
import csv
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.config import ModelSpec, TaskSpec, load_models, load_suite, selected_judge_model
from harness.runner import generate_with_retries, provider_for
from harness.scoring.judge import score_from_judge_json
from harness.store import RunStore


DEFAULT_VLM_RUBRIC = (
    "Judge the screenshot as a viewer of the rendered page. Reward a complete, styled, "
    "readable layout that fulfills the task; penalize blank pages, raw unrendered code, "
    "overlapping or clipped elements, unstyled default text, and missing content."
)

KNOWN_FLAGS = (
    "blank_page",
    "raw_code_visible",
    "broken_layout",
    "unstyled",
    "clipped_content",
    "missing_content",
)


def vlm_judge_json_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "vlm_judge.json"


def vlm_judge_csv_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "vlm_judge.csv"


def load_vlm_judge(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = vlm_judge_json_path(run_id, runs_root)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def vlm_rubric_prompt(task_prompt: str, rubric: str | None) -> str:
    return (
        "You are shown a screenshot of a rendered single-file HTML artifact that a model "
        "produced for the task below. Score the VISUAL result against the rubric. Return only "
        'JSON with keys "score" (0 to 1), "rationale", and "flags" (a list drawn from: '
        f"{', '.join(KNOWN_FLAGS)}; empty when none apply).\n\n"
        f"TASK:\n{task_prompt}\n\nRUBRIC:\n{rubric or DEFAULT_VLM_RUBRIC}"
    )


async def judge_screenshots_run(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model_name: str | None = None,
    mock: bool | None = None,
    force: bool = False,
    render_missing: bool = True,
    width: int = 1280,
    height: int = 720,
) -> Path:
    suite = load_suite(suite_path)
    metadata = _load_run_metadata(run_id, runs_root)
    use_mock = bool(metadata.get("mock")) if mock is None else mock
    if judge_model_name:
        suite = suite.model_copy(update={"judge_model": judge_model_name})
    judge_model = selected_judge_model(suite, load_models(), use_mock)
    if judge_model is None:
        raise ValueError("no judge model configured")

    store = RunStore.open_existing(run_id, runs_root)
    task_by_id = {task.id: task for task in suite.tasks}
    existing = load_vlm_judge(run_id, runs_root) or {}
    existing_by_row = {
        item["row_id"]: item
        for item in existing.get("judgments", [])
        if isinstance(item, dict) and item.get("row_id")
    }

    judgments: list[dict[str, Any]] = []
    for row in store.rows():
        if row["track"] != "showcase" or row.get("error") or not row.get("artifact_path"):
            continue
        task = task_by_id.get(row["task_id"])
        if task is None:
            continue
        cached = existing_by_row.get(row["row_id"])
        if cached and not force and cached.get("judge_model") == judge_model.name:
            judgments.append(cached)
            continue
        judgments.append(
            await _judge_row(
                row=row,
                task=task,
                judge_model=judge_model,
                store=store,
                use_mock=use_mock,
                render_missing=render_missing,
                width=width,
                height=height,
                timeout_s=suite.timeout_s,
                max_retries=suite.max_retries,
                backoff_s=suite.retry_backoff_s,
            )
        )

    output = {
        "run_id": run_id,
        "suite": suite.name,
        "judge_model": judge_model.name,
        "judge_provider": judge_model.provider,
        "updated_at_utc": datetime.now(UTC).isoformat(),
        "judgments": sorted(judgments, key=lambda item: item["row_id"]),
        "leaderboard": vlm_leaderboard(judgments),
    }
    path = vlm_judge_json_path(run_id, runs_root)
    path.write_text(json.dumps(output, indent=2, default=str), encoding="utf-8")
    export_vlm_judge_csv(run_id, runs_root, output)
    return path


async def _judge_row(
    row: dict[str, Any],
    task: TaskSpec,
    judge_model: ModelSpec,
    store: RunStore,
    use_mock: bool,
    render_missing: bool,
    width: int,
    height: int,
    timeout_s: float,
    max_retries: int,
    backoff_s: float,
) -> dict[str, Any]:
    base = {
        "row_id": row["row_id"],
        "task_id": row["task_id"],
        "model_name": row["model_name"],
        "repeat": int(row["repeat"]),
        "judge_model": judge_model.name,
        "judge_provider": judge_model.provider,
    }
    screenshot = store.root / "screenshots" / f"{row['row_id']}.png"
    if not screenshot.exists() and render_missing and not use_mock:
        try:
            from harness.showcase.render import render_html_file

            screenshot.parent.mkdir(parents=True, exist_ok=True)
            await render_html_file(Path(row["artifact_path"]), screenshot, width=width, height=height)
        except Exception as exc:
            return {**base, "score": None, "error": f"screenshot render failed: {exc}"}
    if not screenshot.exists() and not use_mock:
        return {**base, "score": None, "error": "screenshot missing and rendering disabled"}

    judge_task = TaskSpec(
        id=f"__vlm_judge__{task.id}__{row['row_id']}",
        track="instruction",
        prompt=vlm_rubric_prompt(task.prompt, task.rubric),
        scorer="json_schema",
        image_paths=[str(screenshot)] if screenshot.exists() else [],
    )
    completion = await generate_with_retries(
        provider_for(judge_model),
        judge_task,
        judge_model,
        timeout_s=timeout_s,
        max_retries=max_retries,
        backoff_s=backoff_s,
    )
    base.update(
        {
            "screenshot": str(screenshot) if screenshot.exists() else None,
            "judge_cost_usd": completion.cost_usd,
            "judge_input_tokens": completion.input_tokens,
            "judge_output_tokens": completion.output_tokens,
            "judge_total_s": completion.total_s,
        }
    )
    if completion.error:
        return {**base, "score": None, "error": completion.error}
    try:
        result = score_from_judge_json(completion.text)
    except Exception as exc:
        return {**base, "score": None, "error": f"judge parse failed: {exc}", "judge_text": completion.text}
    flags = result.details.get("flags") or []
    if not isinstance(flags, list):
        flags = [str(flags)]
    return {
        **base,
        "score": result.score,
        "passed": result.passed,
        "rationale": result.details.get("rationale", ""),
        "flags": [str(flag) for flag in flags],
        "error": None,
    }


def vlm_leaderboard(judgments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"model_name": "", "judged": 0, "errors": 0, "score_sum": 0.0, "flags": defaultdict(int), "judge_cost_usd": 0.0}
    )
    for item in judgments:
        entry = stats[item["model_name"]]
        entry["model_name"] = item["model_name"]
        entry["judge_cost_usd"] += float(item.get("judge_cost_usd") or 0.0)
        if item.get("error") or item.get("score") is None:
            entry["errors"] += 1
            continue
        entry["judged"] += 1
        entry["score_sum"] += float(item["score"])
        for flag in item.get("flags") or []:
            entry["flags"][flag] += 1
    out = []
    for entry in stats.values():
        judged = entry["judged"]
        out.append(
            {
                "model_name": entry["model_name"],
                "judged": judged,
                "errors": entry["errors"],
                "avg_visual_score": entry["score_sum"] / judged if judged else None,
                "flags": dict(entry["flags"]),
                "judge_cost_usd": entry["judge_cost_usd"],
            }
        )
    return sorted(out, key=lambda item: (item["avg_visual_score"] is not None, item["avg_visual_score"] or 0.0), reverse=True)


def export_vlm_judge_csv(
    run_id: str,
    runs_root: Path = Path("runs"),
    data: dict[str, Any] | None = None,
) -> Path:
    data = data or load_vlm_judge(run_id, runs_root) or {"judgments": []}
    path = vlm_judge_csv_path(run_id, runs_root)
    fields = ["row_id", "task_id", "model_name", "repeat", "score", "flags", "rationale", "error", "judge_model", "judge_cost_usd"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for item in data.get("judgments", []):
            row = {field: item.get(field, "") for field in fields}
            if isinstance(row.get("flags"), list):
                row["flags"] = ", ".join(row["flags"])
            writer.writerow(row)
    return path


def _load_run_metadata(run_id: str, runs_root: Path) -> dict[str, Any]:
    path = runs_root / run_id / "run.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def judge_screenshots_run_sync(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model_name: str | None = None,
    mock: bool | None = None,
    force: bool = False,
    render_missing: bool = True,
    width: int = 1280,
    height: int = 720,
) -> Path:
    return asyncio.run(
        judge_screenshots_run(
            run_id,
            suite_path,
            runs_root,
            judge_model_name=judge_model_name,
            mock=mock,
            force=force,
            render_missing=render_missing,
            width=width,
            height=height,
        )
    )
