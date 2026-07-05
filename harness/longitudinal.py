"""Phase 4 longitudinal store + regression alerts.

A cross-run index (`runs/index.sqlite`) with one aggregated row per
(run, model, task). It is populated on `RunStore.export_all` so every completed
run lands in history automatically. On top of it:

- `timeline` — the same suite tracked across runs/dates for a trend view.
- `regression_check` — a candidate run vs a pinned (or previous) baseline,
  gated on statistically significant score drops and cost jumps, writing a
  markdown alert. Suitable for CI or a scheduled cron.

Only tasks with a matching `task_fingerprint` are compared, so an edited task is
never silently counted as a regression. Mock runs are recorded but excluded from
history queries by default (`include_mock`).
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from harness.report.analytics import load_run_metadata
from harness.stats import delta_significance
from harness.store import RunStore

# A cost jump above this fraction is flagged even without a score regression.
COST_REGRESSION_FRACTION = 0.20

INDEX_SCHEMA = """
create table if not exists history (
  run_id text not null,
  created_at_utc text,
  suite text,
  mock integer,
  model_name text not null,
  model_id text,
  track text,
  task_id text not null,
  task_fingerprint text,
  repeats integer,
  score real,
  pass_rate real,
  cost_usd real,
  ttft_s real,
  total_s real,
  tokens_per_sec real,
  primary key (run_id, model_name, task_id)
);
"""


def index_db_path(runs_root: Path = Path("runs")) -> Path:
    return runs_root / "index.sqlite"


def _connect(runs_root: Path) -> sqlite3.Connection:
    runs_root.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(index_db_path(runs_root))
    conn.execute(INDEX_SCHEMA)
    conn.commit()
    return conn


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def index_run(run_id: str, runs_root: Path = Path("runs")) -> int:
    """Aggregate a run's rows by (model, task) and upsert into the history index."""
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    if not rows:
        return 0
    metadata = load_run_metadata(run_id, runs_root) or {}
    suite = (metadata.get("suite") or {}).get("name") if isinstance(metadata.get("suite"), dict) else metadata.get("suite")
    created_at = metadata.get("created_at_utc")
    mock = 1 if metadata.get("mock") else 0

    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[(row["model_name"], row["task_id"])].append(row)

    records = []
    for (model_name, task_id), items in grouped.items():
        first = items[0]
        scores = [float(r["score"] or 0) for r in items]
        passed = [int(r["passed"] or 0) for r in items]
        costs = [float(r["cost_usd"] or 0) + float(r.get("judge_cost_usd") or 0) for r in items]
        records.append(
            (
                run_id,
                created_at,
                suite,
                mock,
                model_name,
                first.get("model_id"),
                first.get("track"),
                task_id,
                first.get("task_fingerprint"),
                len(items),
                _mean(scores),
                _mean(passed),
                _mean(costs),
                _mean([float(r["ttft_s"] or 0) for r in items]),
                _mean([float(r["total_s"] or 0) for r in items]),
                _mean([float(r["tokens_per_sec"] or 0) for r in items]),
            )
        )

    conn = _connect(runs_root)
    try:
        conn.executemany(
            "insert or replace into history ("
            "run_id, created_at_utc, suite, mock, model_name, model_id, track, task_id, "
            "task_fingerprint, repeats, score, pass_rate, cost_usd, ttft_s, total_s, tokens_per_sec"
            ") values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            records,
        )
        conn.commit()
    finally:
        conn.close()
    return len(records)


def _rows_to_dicts(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def load_history(
    runs_root: Path = Path("runs"),
    suite: str | None = None,
    include_mock: bool = False,
) -> list[dict[str, Any]]:
    if not index_db_path(runs_root).exists():
        return []
    conn = _connect(runs_root)
    try:
        clauses = []
        params: list[Any] = []
        if suite is not None:
            clauses.append("suite = ?")
            params.append(suite)
        if not include_mock:
            clauses.append("coalesce(mock, 0) = 0")
        where = f" where {' and '.join(clauses)}" if clauses else ""
        cur = conn.execute(
            f"select * from history{where} order by created_at_utc, run_id, model_name, task_id",
            params,
        )
        return _rows_to_dicts(cur)
    finally:
        conn.close()


def list_indexed_suites(runs_root: Path = Path("runs"), include_mock: bool = False) -> list[str]:
    return sorted({row["suite"] for row in load_history(runs_root, include_mock=include_mock) if row["suite"]})


def _ordered_runs(history: list[dict[str, Any]]) -> list[str]:
    """Run ids for a suite in chronological order (created_at, then run_id)."""
    seen: dict[str, str] = {}
    for row in history:
        seen.setdefault(row["run_id"], row.get("created_at_utc") or "")
    return [run_id for run_id, _ in sorted(seen.items(), key=lambda kv: (kv[1], kv[0]))]


def timeline(
    suite: str,
    runs_root: Path = Path("runs"),
    include_mock: bool = False,
) -> dict[str, Any]:
    """Per-model score/cost/latency trend across runs of a suite."""
    history = load_history(runs_root, suite=suite, include_mock=include_mock)
    run_order = _ordered_runs(history)
    order_index = {run_id: i for i, run_id in enumerate(run_order)}
    run_dates = {row["run_id"]: row.get("created_at_utc") for row in history}

    by_run_model: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in history:
        by_run_model[(row["run_id"], row["model_name"])].append(row)

    series: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (run_id, model_name), items in by_run_model.items():
        series[model_name].append(
            {
                "run_id": run_id,
                "created_at_utc": run_dates.get(run_id),
                "order": order_index.get(run_id, 0),
                "n_tasks": len(items),
                "avg_score": _mean([r["score"] for r in items]),
                "pass_rate": _mean([r["pass_rate"] for r in items]),
                "avg_cost": _mean([r["cost_usd"] for r in items]),
                "avg_ttft_s": _mean([r["ttft_s"] for r in items]),
                "avg_tokens_per_sec": _mean([r["tokens_per_sec"] for r in items]),
            }
        )
    for model_name in series:
        series[model_name].sort(key=lambda point: point["order"])
    return {
        "suite": suite,
        "runs": run_order,
        "models": dict(sorted(series.items())),
    }


def baselines_path(runs_root: Path = Path("runs")) -> Path:
    return runs_root / "baselines.json"


def load_baselines(runs_root: Path = Path("runs")) -> dict[str, str]:
    path = baselines_path(runs_root)
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def pin_baseline(suite: str, run_id: str, runs_root: Path = Path("runs")) -> Path:
    baselines = load_baselines(runs_root)
    baselines[suite] = run_id
    path = baselines_path(runs_root)
    path.write_text(json.dumps(baselines, indent=2, sort_keys=True), encoding="utf-8")
    return path


def _resolve_pair(
    suite: str,
    history: list[dict[str, Any]],
    runs_root: Path,
    baseline: str | None,
    candidate: str | None,
) -> tuple[str | None, str | None]:
    run_order = _ordered_runs(history)
    resolved_candidate = candidate or (run_order[-1] if run_order else None)
    if baseline is not None:
        return baseline, resolved_candidate
    pinned = load_baselines(runs_root).get(suite)
    if pinned and pinned != resolved_candidate:
        return pinned, resolved_candidate
    # Fall back to the run immediately before the candidate.
    if resolved_candidate in run_order:
        idx = run_order.index(resolved_candidate)
        if idx > 0:
            return run_order[idx - 1], resolved_candidate
    return None, resolved_candidate


def regression_check(
    suite: str,
    runs_root: Path = Path("runs"),
    baseline: str | None = None,
    candidate: str | None = None,
    include_mock: bool = False,
) -> dict[str, Any]:
    """Compare candidate vs baseline per model over fingerprint-matched tasks."""
    history = load_history(runs_root, suite=suite, include_mock=include_mock)
    baseline_id, candidate_id = _resolve_pair(suite, history, runs_root, baseline, candidate)

    result: dict[str, Any] = {
        "suite": suite,
        "baseline_run_id": baseline_id,
        "candidate_run_id": candidate_id,
        "baseline_source": "explicit" if baseline else ("pinned" if load_baselines(runs_root).get(suite) == baseline_id else "previous"),
        "models": [],
        "regressions": [],
        "improvements": [],
        "fingerprint_mismatches": [],
        "has_regression": False,
    }
    if not baseline_id or not candidate_id or baseline_id == candidate_id:
        result["error"] = "no baseline/candidate pair available"
        return result

    base_rows = {(r["model_name"], r["task_id"]): r for r in history if r["run_id"] == baseline_id}
    cand_rows = {(r["model_name"], r["task_id"]): r for r in history if r["run_id"] == candidate_id}
    shared_keys = sorted(set(base_rows) & set(cand_rows))

    by_model: dict[str, dict[str, list[float]]] = defaultdict(lambda: {"base": [], "cand": [], "base_cost": [], "cand_cost": []})
    for key in shared_keys:
        b = base_rows[key]
        c = cand_rows[key]
        if b.get("task_fingerprint") and c.get("task_fingerprint") and b["task_fingerprint"] != c["task_fingerprint"]:
            result["fingerprint_mismatches"].append({"model_name": key[0], "task_id": key[1]})
            continue
        model = key[0]
        by_model[model]["base"].append(float(b["score"]))
        by_model[model]["cand"].append(float(c["score"]))
        by_model[model]["base_cost"].append(float(b["cost_usd"]))
        by_model[model]["cand_cost"].append(float(c["cost_usd"]))

    for model in sorted(by_model):
        buckets = by_model[model]
        stats = delta_significance(buckets["base"], buckets["cand"])
        base_cost = _mean(buckets["base_cost"])
        cand_cost = _mean(buckets["cand_cost"])
        cost_delta = cand_cost - base_cost
        cost_frac = (cost_delta / base_cost) if base_cost > 0 else (1.0 if cost_delta > 0 else 0.0)
        score_regression = bool(stats["significant"] and stats["delta"] < 0)
        score_improvement = bool(stats["significant"] and stats["delta"] > 0)
        cost_regression = bool(cost_frac > COST_REGRESSION_FRACTION)
        entry = {
            "model_name": model,
            "n_tasks": len(buckets["base"]),
            "base_score": _mean(buckets["base"]),
            "candidate_score": _mean(buckets["cand"]),
            "delta": stats["delta"],
            "ci_low": stats["ci_low"],
            "ci_high": stats["ci_high"],
            "significant": bool(stats["significant"]),
            "base_cost": base_cost,
            "candidate_cost": cand_cost,
            "cost_delta": cost_delta,
            "cost_fraction": cost_frac,
            "score_regression": score_regression,
            "cost_regression": cost_regression,
            "verdict": _model_verdict(score_regression, score_improvement, cost_regression),
        }
        result["models"].append(entry)
        if score_regression:
            result["regressions"].append(entry)
        if score_improvement:
            result["improvements"].append(entry)

    result["has_regression"] = bool(result["regressions"])
    result["has_cost_regression"] = any(m["cost_regression"] for m in result["models"])
    return result


def _model_verdict(score_regression: bool, score_improvement: bool, cost_regression: bool) -> str:
    if score_regression:
        return "regression"
    if score_improvement and cost_regression:
        return "improved (costlier)"
    if score_improvement:
        return "improvement"
    if cost_regression:
        return "cost regression"
    return "stable"


def render_regression_md(result: dict[str, Any]) -> str:
    lines = [f"# Regression Check: {result['suite']}", ""]
    if result.get("error"):
        lines.append(f"> {result['error']}")
        return "\n".join(lines) + "\n"
    lines.append(f"- Baseline: `{result['baseline_run_id']}` ({result['baseline_source']})")
    lines.append(f"- Candidate: `{result['candidate_run_id']}`")
    status = "REGRESSION" if result["has_regression"] else "ok"
    lines.append(f"- Status: **{status}**")
    lines.append("")

    if result["regressions"]:
        lines.append("## Regressions")
        lines.append("")
        for m in result["regressions"]:
            lines.append(
                f"- **{m['model_name']}**: {m['base_score']:.3f} → {m['candidate_score']:.3f} "
                f"(Δ {m['delta']:+.3f}, CI [{m['ci_low']:+.3f}, {m['ci_high']:+.3f}], n={m['n_tasks']})"
            )
        lines.append("")

    lines.append("## Per-Model")
    lines.append("")
    lines.append("| Model | Base | Cand | Δ score | Significant | Base cost | Cand cost | Δ cost | Verdict |")
    lines.append("|---|---:|---:|---:|:--:|---:|---:|---:|---|")
    for m in result["models"]:
        lines.append(
            f"| {m['model_name']} | {m['base_score']:.3f} | {m['candidate_score']:.3f} | "
            f"{m['delta']:+.3f} | {'yes' if m['significant'] else 'no'} | "
            f"${m['base_cost']:.6f} | ${m['candidate_cost']:.6f} | {m['cost_fraction'] * 100:+.0f}% | {m['verdict']} |"
        )
    lines.append("")

    if result["fingerprint_mismatches"]:
        lines.append("## Skipped (task changed since baseline)")
        lines.append("")
        for item in result["fingerprint_mismatches"]:
            lines.append(f"- {item['model_name']} / {item['task_id']}")
        lines.append("")
    return "\n".join(lines)


def write_regression_report(
    suite: str,
    runs_root: Path = Path("runs"),
    baseline: str | None = None,
    candidate: str | None = None,
    include_mock: bool = False,
) -> tuple[dict[str, Any], Path | None]:
    result = regression_check(suite, runs_root, baseline, candidate, include_mock)
    candidate_id = result.get("candidate_run_id")
    if not candidate_id:
        return result, None
    out = runs_root / candidate_id / "regression.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_regression_md(result), encoding="utf-8")
    (runs_root / candidate_id / "regression.json").write_text(
        json.dumps(result, indent=2, default=str), encoding="utf-8"
    )
    return result, out
