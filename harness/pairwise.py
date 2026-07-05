from __future__ import annotations

import asyncio
import csv
import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.config import ModelSpec, TaskSpec, load_models, load_suite, selected_judge_model
from harness.runner import generate_with_retries, provider_for
from harness.scoring.judge import pairwise_prompt, parse_pairwise_judge_json
from harness.store import RunStore


DEFAULT_PAIRWISE_RUBRIC = (
    "Prefer the answer that better satisfies the original task, is more complete, is easier to "
    "understand, avoids broken or unsafe output, and would be more useful as a video showcase."
)
DEFAULT_ELO_RATING = 1000.0
DEFAULT_ELO_K = 32.0


def pairwise_json_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "pairwise.json"


def pairwise_csv_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "pairwise.csv"


def load_pairwise(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = pairwise_json_path(run_id, runs_root)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


async def judge_showcase_run(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model_name: str | None = None,
    judge_model_names: list[str] | None = None,
    mock: bool | None = None,
    force: bool = False,
) -> Path:
    suite = load_suite(suite_path)
    metadata = _load_run_metadata(run_id, runs_root)
    use_mock = bool(metadata.get("mock")) if mock is None else mock
    all_models = load_models()
    judge_models = _judge_models(suite, all_models, use_mock, judge_model_name, judge_model_names)
    if not judge_models:
        raise ValueError("no judge model configured")
    judge_model_labels = [model.name for model in judge_models]

    store = RunStore.open_existing(run_id, runs_root)
    task_by_id = {task.id: task for task in suite.tasks}
    existing = load_pairwise(run_id, runs_root) or {}
    existing_by_id = {
        item["comparison_id"]: item
        for item in existing.get("comparisons", [])
        if isinstance(item, dict) and item.get("comparison_id")
    }

    comparisons: list[dict[str, Any]] = []
    for group_key, rows in _showcase_groups(store.rows()).items():
        task_id = group_key.split("::", 1)[0]
        task = task_by_id.get(task_id)
        if task is None:
            continue
        for left_index in range(len(rows)):
            for right_index in range(left_index + 1, len(rows)):
                left = rows[left_index]
                right = rows[right_index]
                comparison_id = _comparison_id(task_id, int(left["repeat"]), left["row_id"], right["row_id"])
                if (
                    comparison_id in existing_by_id
                    and not force
                    and _comparison_matches_judges(existing_by_id[comparison_id], judge_model_labels)
                ):
                    comparisons.append(existing_by_id[comparison_id])
                    continue
                comparisons.append(
                    await _judge_pair(
                        task=task,
                        left=left,
                        right=right,
                        judge_models=judge_models,
                        timeout_s=suite.timeout_s,
                        max_retries=suite.max_retries,
                        backoff_s=suite.retry_backoff_s,
                        comparison_id=comparison_id,
                    )
                )

    output = {
        "run_id": run_id,
        "suite": suite.name,
        "judge_model": ", ".join(judge_model_labels),
        "judge_models": judge_model_labels,
        "judge_provider": ", ".join(model.provider for model in judge_models),
        "updated_at_utc": datetime.now(UTC).isoformat(),
        "comparisons": sorted(comparisons, key=lambda item: item["comparison_id"]),
        "leaderboard": pairwise_leaderboard(comparisons),
    }
    path = pairwise_json_path(run_id, runs_root)
    path.write_text(json.dumps(output, indent=2, default=str), encoding="utf-8")
    export_pairwise_csv(run_id, runs_root, output)
    return path


def export_pairwise_csv(
    run_id: str,
    runs_root: Path = Path("runs"),
    data: dict[str, Any] | None = None,
) -> Path:
    data = data or load_pairwise(run_id, runs_root) or {"comparisons": []}
    path = pairwise_csv_path(run_id, runs_root)
    fields = [
        "comparison_id",
        "task_id",
        "repeat",
        "model_a",
        "model_b",
        "judge_models",
        "winner",
        "status",
        "wins_a",
        "wins_b",
        "ties",
        "judge_cost_usd",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for item in data.get("comparisons", []):
            writer.writerow({field: item.get(field, "") for field in fields})
    return path


def pairwise_leaderboard(comparisons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"model_name": "", "wins": 0, "losses": 0, "ties": 0, "comparisons": 0}
    )
    ratings: dict[str, float] = defaultdict(lambda: DEFAULT_ELO_RATING)
    for item in sorted(comparisons, key=lambda value: value.get("comparison_id", "")):
        model_a = item["model_a"]
        model_b = item["model_b"]
        stats[model_a]["model_name"] = model_a
        stats[model_b]["model_name"] = model_b
        stats[model_a]["comparisons"] += 1
        stats[model_b]["comparisons"] += 1
        winner = item.get("winner")
        if winner == model_a:
            stats[model_a]["wins"] += 1
            stats[model_b]["losses"] += 1
            _update_elo(ratings, model_a, model_b, 1.0)
        elif winner == model_b:
            stats[model_b]["wins"] += 1
            stats[model_a]["losses"] += 1
            _update_elo(ratings, model_a, model_b, 0.0)
        else:
            stats[model_a]["ties"] += 1
            stats[model_b]["ties"] += 1
            if item.get("status") != "error":
                _update_elo(ratings, model_a, model_b, 0.5)
    out = []
    for item in stats.values():
        total = int(item["comparisons"] or 0)
        item["win_rate"] = item["wins"] / total if total else 0.0
        rating = ratings[item["model_name"]]
        item["elo_rating"] = round(rating, 1)
        item["elo_delta"] = round(rating - DEFAULT_ELO_RATING, 1)
        out.append(item)
    return sorted(
        out,
        key=lambda item: (item["elo_rating"], item["wins"], item["win_rate"], -item["losses"]),
        reverse=True,
    )


def _update_elo(ratings: dict[str, float], model_a: str, model_b: str, score_a: float) -> None:
    rating_a = ratings[model_a]
    rating_b = ratings[model_b]
    expected_a = 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))
    expected_b = 1.0 - expected_a
    score_b = 1.0 - score_a
    ratings[model_a] = rating_a + DEFAULT_ELO_K * (score_a - expected_a)
    ratings[model_b] = rating_b + DEFAULT_ELO_K * (score_b - expected_b)


async def _judge_pair(
    task: TaskSpec,
    left: dict[str, Any],
    right: dict[str, Any],
    judge_models: list[ModelSpec],
    timeout_s: float,
    max_retries: int,
    backoff_s: float,
    comparison_id: str,
) -> dict[str, Any]:
    judgments = []
    for judge_model in judge_models:
        judgments.extend(
            [
                await _judge_order(task, left, right, "forward", judge_model, timeout_s, max_retries, backoff_s),
                await _judge_order(task, right, left, "swapped", judge_model, timeout_s, max_retries, backoff_s),
            ]
        )
    resolved = _resolve_winner(left["model_name"], right["model_name"], judgments)
    return {
        "comparison_id": comparison_id,
        "task_id": task.id,
        "repeat": int(left["repeat"]),
        "row_a_id": left["row_id"],
        "row_b_id": right["row_id"],
        "model_a": left["model_name"],
        "model_b": right["model_name"],
        "judge_models": [model.name for model in judge_models],
        "winner": resolved["winner"],
        "status": resolved["status"],
        "wins_a": resolved["wins_a"],
        "wins_b": resolved["wins_b"],
        "ties": resolved["ties"],
        "judge_cost_usd": sum(float(j.get("judge_cost_usd") or 0.0) for j in judgments),
        "judgments": judgments,
    }


async def _judge_order(
    task: TaskSpec,
    row_a: dict[str, Any],
    row_b: dict[str, Any],
    order: str,
    judge_model: ModelSpec,
    timeout_s: float,
    max_retries: int,
    backoff_s: float,
) -> dict[str, Any]:
    prompt = pairwise_prompt(
        prompt=task.prompt,
        answer_a=row_a.get("text") or "",
        answer_b=row_b.get("text") or "",
        rubric=task.rubric or DEFAULT_PAIRWISE_RUBRIC,
    )
    judge_task = TaskSpec(
        id=f"__pairwise_judge__{task.id}__{order}",
        track="instruction",
        prompt=prompt,
        scorer="json_schema",
    )
    completion = await generate_with_retries(
        provider_for(judge_model),
        judge_task,
        judge_model,
        timeout_s=timeout_s,
        max_retries=max_retries,
        backoff_s=backoff_s,
    )
    base = {
        "order": order,
        "row_a_id": row_a["row_id"],
        "row_b_id": row_b["row_id"],
        "model_a": row_a["model_name"],
        "model_b": row_b["model_name"],
        "judge_model": judge_model.name,
        "judge_provider": judge_model.provider,
        "judge_cost_usd": completion.cost_usd,
        "judge_input_tokens": completion.input_tokens,
        "judge_output_tokens": completion.output_tokens,
        "judge_total_s": completion.total_s,
    }
    if completion.error:
        return {**base, "winner_position": None, "winner_model": None, "error": completion.error}
    try:
        parsed = parse_pairwise_judge_json(completion.text)
    except Exception as exc:
        return {
            **base,
            "winner_position": None,
            "winner_model": None,
            "error": f"judge parse failed: {exc}",
            "judge_text": completion.text,
        }
    winner_position = parsed["winner"]
    if winner_position == "A":
        winner_model = row_a["model_name"]
    elif winner_position == "B":
        winner_model = row_b["model_name"]
    else:
        winner_model = "tie"
    return {
        **base,
        "winner_position": winner_position,
        "winner_model": winner_model,
        "rationale": parsed.get("rationale", ""),
        "scores": parsed.get("scores", {}),
        "flags": parsed.get("flags", []),
    }


def _resolve_winner(model_a: str, model_b: str, judgments: list[dict[str, Any]]) -> dict[str, Any]:
    wins_a = sum(1 for item in judgments if item.get("winner_model") == model_a)
    wins_b = sum(1 for item in judgments if item.get("winner_model") == model_b)
    ties = sum(1 for item in judgments if item.get("winner_model") == "tie")
    errors = sum(1 for item in judgments if item.get("error"))
    if errors and errors == len(judgments):
        return {"winner": "tie", "status": "error", "wins_a": wins_a, "wins_b": wins_b, "ties": ties}
    if wins_a > wins_b:
        status = "partial_error" if errors else "resolved"
        return {"winner": model_a, "status": status, "wins_a": wins_a, "wins_b": wins_b, "ties": ties}
    if wins_b > wins_a:
        status = "partial_error" if errors else "resolved"
        return {"winner": model_b, "status": status, "wins_a": wins_a, "wins_b": wins_b, "ties": ties}
    status = "partial_error" if errors else "tie_or_conflict"
    return {"winner": "tie", "status": status, "wins_a": wins_a, "wins_b": wins_b, "ties": ties}


def _showcase_groups(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["track"] == "showcase" and not row.get("error"):
            grouped[f"{row['task_id']}::{row['repeat']}"].append(row)
    return {key: sorted(value, key=lambda row: row["model_name"]) for key, value in grouped.items()}


def _comparison_id(task_id: str, repeat: int, row_a_id: str, row_b_id: str) -> str:
    left, right = sorted([row_a_id, row_b_id])
    raw = f"{task_id}:{repeat}:{left}:{right}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _load_run_metadata(run_id: str, runs_root: Path) -> dict[str, Any]:
    path = runs_root / run_id / "run.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _judge_model(
    suite: Any,
    all_models: list[ModelSpec],
    mock: bool,
    judge_model_name: str | None,
) -> ModelSpec | None:
    if judge_model_name:
        suite = suite.model_copy(update={"judge_model": judge_model_name})
    return selected_judge_model(suite, all_models, mock)


def _judge_models(
    suite: Any,
    all_models: list[ModelSpec],
    mock: bool,
    judge_model_name: str | None,
    judge_model_names: list[str] | None,
) -> list[ModelSpec]:
    names = list(judge_model_names or [])
    if judge_model_name and judge_model_name not in names:
        names.insert(0, judge_model_name)
    if not names:
        model = _judge_model(suite, all_models, mock, None)
        return [model] if model else []
    out = []
    for name in names:
        model = _judge_model(suite, all_models, mock, name)
        if model is None:
            raise ValueError(f"unknown judge model: {name}")
        out.append(model)
    return out


def _comparison_matches_judges(item: dict[str, Any], judge_model_names: list[str]) -> bool:
    existing = item.get("judge_models")
    if existing is None:
        existing = [judgment.get("judge_model") for judgment in item.get("judgments", [])]
    existing_names = sorted({name for name in existing if name})
    expected_names = sorted(set(judge_model_names))
    expected_judgments = 2 * len(judge_model_names)
    return existing_names == expected_names and len(item.get("judgments", [])) == expected_judgments


def judge_showcase_run_sync(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model_name: str | None = None,
    judge_model_names: list[str] | None = None,
    mock: bool | None = None,
    force: bool = False,
) -> Path:
    return asyncio.run(
        judge_showcase_run(
            run_id,
            suite_path,
            runs_root,
            judge_model_name=judge_model_name,
            judge_model_names=judge_model_names,
            mock=mock,
            force=force,
        )
    )
