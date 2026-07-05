from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from harness.report.analytics import compare_runs


def build_delta_brief(
    base_run_id: str,
    candidate_run_id: str,
    runs_root: Path = Path("runs"),
) -> Path:
    data = compare_runs(base_run_id, candidate_run_id, runs_root)
    out_dir = runs_root / candidate_run_id / "comparisons"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{base_run_id}__{candidate_run_id}.md"
    path.write_text(render_delta_brief(data), encoding="utf-8")
    return path


def render_delta_brief(data: dict[str, Any]) -> str:
    delta = data["summary_delta"]
    status_counts = Counter(row["status"] for row in data["rows"])
    model_deltas = _model_deltas(data["rows"])
    lines = [
        f"# Run Delta Brief: {data['candidate_run_id']} vs {data['base_run_id']}",
        "",
        "## Headline",
        "",
        f"- Average score: {_signed(delta['avg_score'], 3)}",
        f"- Passed rows: {_signed_int(delta['passed'])}",
        f"- Total cost: ${delta['total_cost']:+.6f}",
        f"- Row count: {_signed_int(delta['rows'])}",
        f"- Status mix: {_status_mix(status_counts)}",
        "",
        "## Model Movement",
        "",
    ]
    if model_deltas:
        for item in model_deltas[:10]:
            lines.append(
                f"- {item['model_name']}: score {_signed(item['avg_delta_score'], 3)} "
                f"over {item['matched_rows']} matched rows; cost ${item['delta_cost_usd']:+.6f}; "
                f"{item['improvements']} improvements, {item['regressions']} regressions"
            )
    else:
        lines.append("- No matched model rows.")
    lines.extend(["", "## Biggest Improvements", ""])
    lines.extend(_row_bullets(data["improvements"][:8], positive=True))
    lines.extend(["", "## Biggest Regressions", ""])
    lines.extend(_row_bullets(data["regressions"][:8], positive=False))
    lines.extend(["", "## Coverage Changes", ""])
    added = [row for row in data["rows"] if row["status"] == "added"]
    removed = [row for row in data["rows"] if row["status"] == "removed"]
    lines.append(f"- Added rows: {len(added)}")
    lines.append(f"- Removed rows: {len(removed)}")
    if added[:5]:
        lines.append("- Added examples: " + ", ".join(_row_label(row) for row in added[:5]))
    if removed[:5]:
        lines.append("- Removed examples: " + ", ".join(_row_label(row) for row in removed[:5]))
    lines.extend(["", "## Video Beats", ""])
    lines.extend(_video_beats(data, model_deltas, status_counts))
    lines.append("")
    return "\n".join(lines)


def _model_deltas(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["delta_score"] is not None:
            grouped[row["model_name"]].append(row)
    out = []
    for model_name, items in grouped.items():
        out.append(
            {
                "model_name": model_name,
                "matched_rows": len(items),
                "avg_delta_score": sum(float(row["delta_score"]) for row in items) / len(items),
                "delta_cost_usd": sum(
                    float(row["candidate_cost_usd"] or 0) - float(row["base_cost_usd"] or 0)
                    for row in items
                ),
                "improvements": sum(1 for row in items if row["status"] == "improvement"),
                "regressions": sum(1 for row in items if row["status"] == "regression"),
            }
        )
    return sorted(out, key=lambda item: (item["avg_delta_score"], -item["regressions"]), reverse=True)


def _row_bullets(rows: list[dict[str, Any]], positive: bool) -> list[str]:
    if not rows:
        return ["- None."]
    label = "improved" if positive else "regressed"
    return [
        f"- {_row_label(row)} {label} by {_signed(row['delta_score'], 3)} "
        f"({row['base_score']:.3f} -> {row['candidate_score']:.3f})"
        for row in rows
        if row["delta_score"] is not None
    ] or ["- None."]


def _video_beats(
    data: dict[str, Any],
    model_deltas: list[dict[str, Any]],
    status_counts: Counter[str],
) -> list[str]:
    beats = []
    delta = data["summary_delta"]
    if delta["avg_score"] > 0:
        beats.append("- Open with the net quality gain, then show the biggest task-level win.")
    elif delta["avg_score"] < 0:
        beats.append("- Open with the regression risk, then show the most visible failure.")
    else:
        beats.append("- Open with the fact that aggregate quality was flat, then focus on cost/speed or capability shifts.")
    if model_deltas and model_deltas[0]["avg_delta_score"] != 0:
        leader = model_deltas[0]
        beats.append(f"- Highlight {leader['model_name']} as the largest mover by average score delta.")
    if status_counts.get("regression", 0):
        beats.append("- Include a failure-gallery segment for the regressions before the final recommendation.")
    if delta["total_cost"] != 0:
        beats.append("- Call out whether the quality movement is worth the cost movement.")
    return beats


def _row_label(row: dict[str, Any]) -> str:
    return f"{row['model_name']} / {row['track']} / {row['task_id']} r{row['repeat']}"


def _status_mix(counts: Counter[str]) -> str:
    if not counts:
        return "none"
    return ", ".join(f"{name}={counts[name]}" for name in sorted(counts))


def _signed(value: float | int | None, places: int) -> str:
    if value is None:
        return "n/a"
    return f"{float(value):+.{places}f}"


def _signed_int(value: int | None) -> str:
    if value is None:
        return "n/a"
    return f"{int(value):+d}"
