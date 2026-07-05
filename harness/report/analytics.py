from __future__ import annotations

import json
import csv
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any

from harness.scoring.classification import classification_summary
from harness.stats import bootstrap_ci, delta_significance
from harness.store import RunStore


def load_run_metadata(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = runs_root / run_id / "run.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def aggregate_by_model(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    out: list[dict[str, Any]] = []
    for row in rows:
        grouped[row["model_name"]].append(row)
    for model, items in grouped.items():
        n = len(items)
        model_cost = sum(float(r["cost_usd"] or 0) for r in items)
        judge_cost = sum(float(r.get("judge_cost_usd") or 0) for r in items)
        cost = model_cost + judge_cost
        passed = sum(int(r["passed"] or 0) for r in items)
        scores = [float(r["score"] or 0) for r in items]
        avg_score = sum(scores) / n
        score_stdev = statistics.pstdev(scores) if len(scores) > 1 else 0.0
        ci_low, ci_high = bootstrap_ci(scores)
        out.append(
            {
                "model_name": model,
                "avg_score": avg_score,
                "score_ci_low": ci_low,
                "score_ci_high": ci_high,
                "score_stdev": score_stdev,
                "score_min": min(scores),
                "score_max": max(scores),
                "pass_rate": passed / n if n else 0.0,
                "passed": passed,
                "total": n,
                "cost_usd": cost,
                "model_cost_usd": model_cost,
                "judge_cost_usd": judge_cost,
                "cost_per_correct": cost / passed if passed else None,
                "ttft_s": sum(float(r["ttft_s"] or 0) for r in items) / n,
                "total_s": sum(float(r["total_s"] or 0) for r in items) / n,
                "tokens_per_sec": sum(float(r["tokens_per_sec"] or 0) for r in items) / n,
            }
        )
    return sorted(out, key=lambda r: (r["avg_score"], -r["cost_usd"]), reverse=True)


def aggregate_by_track(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    out: list[dict[str, Any]] = []
    for row in rows:
        grouped[row["track"]].append(row)
    for track, items in grouped.items():
        n = len(items)
        scores = [float(r["score"] or 0) for r in items]
        out.append(
            {
                "track": track,
                "avg_score": sum(scores) / n,
                "score_stdev": statistics.pstdev(scores) if len(scores) > 1 else 0.0,
                "passed": sum(int(r["passed"] or 0) for r in items),
                "total": n,
            }
        )
    return sorted(out, key=lambda r: r["track"])


def aggregate_by_model_track(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    out: list[dict[str, Any]] = []
    for row in rows:
        grouped[(row["model_name"], row["track"])].append(row)
    for (model, track), items in grouped.items():
        n = len(items)
        scores = [float(r["score"] or 0) for r in items]
        passed = sum(int(r["passed"] or 0) for r in items)
        out.append(
            {
                "model_name": model,
                "track": track,
                "avg_score": sum(scores) / n,
                "pass_rate": passed / n if n else 0.0,
                "passed": passed,
                "total": n,
            }
        )
    return sorted(out, key=lambda r: (r["track"], r["model_name"]))


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    models = {row["model_name"] for row in rows}
    tasks = {row["task_id"] for row in rows}
    model_cost = sum(float(row["cost_usd"] or 0) for row in rows)
    judge_cost = sum(float(row.get("judge_cost_usd") or 0) for row in rows)
    passed = sum(int(row["passed"] or 0) for row in rows)
    return {
        "rows": len(rows),
        "models": len(models),
        "tasks": len(tasks),
        "passed": passed,
        "total_cost": model_cost + judge_cost,
        "model_cost": model_cost,
        "judge_cost": judge_cost,
        "avg_score": sum(float(row["score"] or 0) for row in rows) / len(rows) if rows else 0.0,
    }


def failure_mode_counts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        mode = row.get("failure_mode") or ("none" if row.get("passed") else "wrong_answer")
        if mode == "none":
            continue
        grouped[(row["model_name"], mode)] += 1
    return sorted(
        [
            {"model_name": model, "failure_mode": mode, "count": count}
            for (model, mode), count in grouped.items()
        ],
        key=lambda r: (-r["count"], r["model_name"], r["failure_mode"]),
    )


def failure_rows(rows: list[dict[str, Any]], threshold: float = 1.0, limit: int = 100) -> list[dict[str, Any]]:
    failures = []
    for row in rows:
        score = float(row["score"] or 0)
        if row.get("error") or not bool(row.get("passed")) or score < threshold:
            text = (row.get("text") or "").replace("\r", " ").replace("\n", " ").strip()
            if len(text) > 320:
                text = f"{text[:317]}..."
            failures.append(
                {
                    "row_id": row.get("row_id", ""),
                    "failure_mode": row.get("failure_mode") or "",
                    "track": row.get("track", ""),
                    "task_id": row["task_id"],
                    "model_name": row["model_name"],
                    "repeat": row.get("repeat", 1),
                    "score": score,
                    "passed": int(row.get("passed") or 0),
                    "error": row.get("error") or "",
                    "cost_usd": float(row.get("cost_usd") or 0),
                    "artifact_path": row.get("artifact_path") or "",
                    "text_preview": text,
                }
            )
    return sorted(failures, key=lambda row: (row["passed"], row["score"], row["track"], row["task_id"]))[:limit]


def run_analytics(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any]:
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    return {
        "run_id": run_id,
        "metadata": load_run_metadata(run_id, runs_root),
        "summary": summary(rows),
        "models": aggregate_by_model(rows),
        "tracks": aggregate_by_track(rows),
        "capabilities": aggregate_by_model_track(rows),
        "failures": failure_rows(rows),
        "failure_modes": failure_mode_counts(rows),
        "classification": classification_summary(rows),
        "rows": rows,
    }


def compare_runs(
    base_run_id: str,
    candidate_run_id: str,
    runs_root: Path = Path("runs"),
) -> dict[str, Any]:
    base = run_analytics(base_run_id, runs_root)
    candidate = run_analytics(candidate_run_id, runs_root)
    base_rows = _row_index(base["rows"])
    candidate_rows = _row_index(candidate["rows"])
    keys = sorted(set(base_rows) | set(candidate_rows))
    rows = []
    fingerprint_mismatches = []
    for key in keys:
        base_row = base_rows.get(key)
        candidate_row = candidate_rows.get(key)
        if (
            base_row is not None
            and candidate_row is not None
            and base_row.get("task_fingerprint")
            and candidate_row.get("task_fingerprint")
            and base_row["task_fingerprint"] != candidate_row["task_fingerprint"]
        ):
            fingerprint_mismatches.append({"track": key[0], "task_id": key[1], "model_name": key[2]})
        base_score = float(base_row["score"]) if base_row else None
        candidate_score = float(candidate_row["score"]) if candidate_row else None
        delta_score = (
            candidate_score - base_score
            if candidate_score is not None and base_score is not None
            else None
        )
        rows.append(
            {
                "track": key[0],
                "task_id": key[1],
                "model_name": key[2],
                "repeat": key[3],
                "base_score": base_score,
                "candidate_score": candidate_score,
                "delta_score": delta_score,
                "base_passed": int(base_row["passed"]) if base_row else None,
                "candidate_passed": int(candidate_row["passed"]) if candidate_row else None,
                "base_cost_usd": float(base_row["cost_usd"] or 0) if base_row else None,
                "candidate_cost_usd": float(candidate_row["cost_usd"] or 0) if candidate_row else None,
                "base_error": base_row.get("error") if base_row else None,
                "candidate_error": candidate_row.get("error") if candidate_row else None,
                "status": _comparison_status(base_row, candidate_row, delta_score),
            }
        )

    regressions = [row for row in rows if row["status"] == "regression"]
    improvements = [row for row in rows if row["status"] == "improvement"]

    base_scores_by_model: dict[str, list[float]] = defaultdict(list)
    candidate_scores_by_model: dict[str, list[float]] = defaultdict(list)
    for row in base["rows"]:
        base_scores_by_model[row["model_name"]].append(float(row["score"] or 0))
    for row in candidate["rows"]:
        candidate_scores_by_model[row["model_name"]].append(float(row["score"] or 0))
    model_deltas = []
    for model in sorted(set(base_scores_by_model) & set(candidate_scores_by_model)):
        stats = delta_significance(base_scores_by_model[model], candidate_scores_by_model[model])
        model_deltas.append(
            {
                "model_name": model,
                "n_base": len(base_scores_by_model[model]),
                "n_candidate": len(candidate_scores_by_model[model]),
                **stats,
            }
        )

    return {
        "base_run_id": base_run_id,
        "candidate_run_id": candidate_run_id,
        "base_summary": base["summary"],
        "candidate_summary": candidate["summary"],
        "summary_delta": {
            "avg_score": candidate["summary"]["avg_score"] - base["summary"]["avg_score"],
            "passed": candidate["summary"]["passed"] - base["summary"]["passed"],
            "total_cost": candidate["summary"]["total_cost"] - base["summary"]["total_cost"],
            "rows": candidate["summary"]["rows"] - base["summary"]["rows"],
        },
        "rows": rows,
        "model_deltas": model_deltas,
        "fingerprint_mismatches": fingerprint_mismatches,
        "regressions": sorted(regressions, key=lambda row: row["delta_score"] if row["delta_score"] is not None else 0),
        "improvements": sorted(improvements, key=lambda row: row["delta_score"] if row["delta_score"] is not None else 0, reverse=True),
    }


def write_run_comparison(
    base_run_id: str,
    candidate_run_id: str,
    runs_root: Path = Path("runs"),
) -> dict[str, Path]:
    data = compare_runs(base_run_id, candidate_run_id, runs_root)
    out_dir = runs_root / candidate_run_id / "comparisons"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{base_run_id}__{candidate_run_id}"
    json_path = out_dir / f"{stem}.json"
    csv_path = out_dir / f"{stem}.csv"
    json_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
    fields = [
        "track",
        "task_id",
        "model_name",
        "repeat",
        "base_score",
        "candidate_score",
        "delta_score",
        "base_passed",
        "candidate_passed",
        "base_cost_usd",
        "candidate_cost_usd",
        "status",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows([{field: row.get(field) for field in fields} for row in data["rows"]])
    return {"json": json_path, "csv": csv_path}


def list_runs(runs_root: Path = Path("runs")) -> list[str]:
    if not runs_root.exists():
        return []
    return [
        path.name
        for path in sorted(runs_root.iterdir(), reverse=True)
        if path.is_dir() and (path / "results.sqlite").exists()
    ]


def _row_index(rows: list[dict[str, Any]]) -> dict[tuple[str, str, str, int], dict[str, Any]]:
    return {
        (row["track"], row["task_id"], row["model_name"], int(row["repeat"])): row
        for row in rows
    }


def _comparison_status(base_row: dict[str, Any] | None, candidate_row: dict[str, Any] | None, delta_score: float | None) -> str:
    if base_row is None:
        return "added"
    if candidate_row is None:
        return "missing"
    if delta_score is None:
        return "unknown"
    if delta_score <= -0.001:
        return "regression"
    if delta_score >= 0.001:
        return "improvement"
    return "unchanged"
