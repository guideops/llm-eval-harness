from __future__ import annotations

from pathlib import Path
from typing import Any

from harness.pairwise import load_pairwise
from harness.report.analytics import load_run_metadata, run_analytics
from harness.report.reference import load_reference
from harness.review import review_summary


def build_brief(run_id: str, runs_root: Path = Path("runs")) -> Path:
    data = run_analytics(run_id, runs_root)
    metadata = load_run_metadata(run_id, runs_root) or {}
    pairwise = load_pairwise(run_id, runs_root)
    reference = load_reference(run_id, runs_root)
    review = review_summary(run_id, runs_root)

    lines: list[str] = []
    summary = data["summary"]
    models = data["models"]
    tracks = data["tracks"]
    failures = data["failures"]
    rows = data["rows"]

    suite = metadata.get("suite", {})
    lines.append(f"# LLM Eval Brief: {run_id}")
    lines.append("")
    lines.append("## Run Context")
    lines.append("")
    lines.append(f"- Suite: {suite.get('name', 'unknown')}")
    lines.append(f"- Mock run: {metadata.get('mock', False)}")
    lines.append(f"- Created: {metadata.get('created_at_utc', '')}")
    lines.append(f"- Rows: {summary['rows']}")
    lines.append(f"- Models: {summary['models']}")
    lines.append(f"- Tasks: {summary['tasks']}")
    lines.append("")

    lines.append("## Headline Metrics")
    lines.append("")
    lines.append(f"- Average score: {summary['avg_score']:.3f}")
    lines.append(f"- Passed rows: {summary['passed']}/{summary['rows']}")
    lines.append(f"- Total cost: {_money(summary['total_cost'])}")
    if models:
        best = models[0]
        lines.append(f"- Top model by average score: {best['model_name']} ({best['avg_score']:.3f})")
        cheapest = _cheapest_correct(models)
        if cheapest:
            lines.append(f"- Lowest cost per correct answer: {cheapest['model_name']} ({_money(cheapest['cost_per_correct'])})")
        fastest = max(models, key=lambda item: item["tokens_per_sec"])
        lines.append(f"- Fastest output: {fastest['model_name']} ({fastest['tokens_per_sec']:.1f} tok/s)")
    lines.append("")

    lines.append("## Model Leaderboard")
    lines.append("")
    lines.append("| Model | Avg Score | Pass Rate | Cost | Cost/Correct | TTFT | Tok/s |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for item in models:
        lines.append(
            "| "
            f"{item['model_name']} | "
            f"{item['avg_score']:.3f} | "
            f"{item['pass_rate']:.0%} | "
            f"{_money(item['cost_usd'])} | "
            f"{_money(item['cost_per_correct']) if item['cost_per_correct'] is not None else 'n/a'} | "
            f"{item['ttft_s']:.3f}s | "
            f"{item['tokens_per_sec']:.1f} |"
        )
    lines.append("")

    lines.append("## Track Readout")
    lines.append("")
    lines.append("| Track | Avg Score | Passed | Score SD |")
    lines.append("|---|---:|---:|---:|")
    for item in tracks:
        lines.append(
            f"| {item['track']} | {item['avg_score']:.3f} | {item['passed']}/{item['total']} | {item['score_stdev']:.3f} |"
        )
    lines.append("")

    lines.append("## Failure Gallery")
    lines.append("")
    if failures:
        for row in failures[:10]:
            lines.append(
                f"- {row['track']} / {row['task_id']} / {row['model_name']}: "
                f"score {row['score']:.2f}; preview: {_one_line(row['text_preview'], 180)}"
            )
    else:
        lines.append("- No failed or low-score rows.")
    lines.append("")

    showcase = [row for row in rows if row["track"] == "showcase"]
    lines.append("## Showcase Artifacts")
    lines.append("")
    if showcase:
        for row in showcase:
            artifact = row.get("artifact_path") or ""
            lines.append(f"- {row['model_name']}: score {float(row['score']):.2f}; artifact: {artifact}")
    else:
        lines.append("- No showcase rows.")
    lines.append("")

    lines.append("## Pairwise Showcase Judge")
    lines.append("")
    if pairwise:
        lines.append(f"- Judge: {pairwise.get('judge_model', '')}")
        lines.append(f"- Comparisons: {len(pairwise.get('comparisons', []))}")
        for item in pairwise.get("leaderboard", [])[:8]:
            lines.append(
                f"- {item['model_name']}: ELO {item.get('elo_rating', 1000.0):.1f} "
                f"({item.get('elo_delta', 0.0):+.1f}), {item['wins']} wins, {item['losses']} losses, "
                f"{item['ties']} ties, win rate {item['win_rate']:.0%}"
            )
    else:
        lines.append("- No pairwise judge data.")
    lines.append("")

    lines.append("## Human Review")
    lines.append("")
    if review["total_labels"]:
        lines.append(
            f"- Labels: {review['total_labels']} total, {review['scored_rows']} scored, "
            f"{review['picked_rows']} picks, {review['noted_rows']} notes"
        )
        for item in review["models"][:8]:
            score = item["human_avg_score"]
            score_text = f"{score:.2f}" if score is not None else "n/a"
            lines.append(
                f"- {item['model_name']}: human avg {score_text}, "
                f"{item['human_picks']} picks, {item['human_scored_rows']} scored rows"
            )
        if review["picks"]:
            lines.append("- Human picks:")
            for row in review["picks"][:8]:
                note = f"; note: {_one_line(row.get('notes') or '', 120)}" if row.get("notes") else ""
                lines.append(f"  - {row['track']} / {row['task_id']} / {row['model_name']}{note}")
    else:
        lines.append("- No human review labels.")
    lines.append("")

    lines.append("## External Reference")
    lines.append("")
    if reference:
        lines.append(f"- Artificial Analysis snapshot: {reference.get('count', 0)} models fetched at {reference.get('fetched_at_utc', '')}")
        top_reference = (reference.get("models") or [])[:5]
        for item in top_reference:
            score = item.get("intelligence_index")
            score_text = f" intelligence {score}" if score is not None else ""
            lines.append(f"- {item.get('model_name', '')} ({item.get('creator') or 'unknown'}){score_text}")
    else:
        lines.append("- No Artificial Analysis snapshot.")
    lines.append("")

    lines.append("## Suggested Video Beats")
    lines.append("")
    lines.append("1. Open with the headline metric change or top model.")
    lines.append("2. Show the quality-versus-cost chart and cost-per-correct tradeoff.")
    lines.append("3. Use the Failure Gallery for concrete limits.")
    lines.append("4. Show the best showcase artifact, then compare it with a weak one.")
    lines.append("5. Close with what changed, what still fails, and what is worth retesting.")
    lines.append("")

    out = runs_root / run_id / "brief.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def _cheapest_correct(models: list[dict[str, Any]]) -> dict[str, Any] | None:
    candidates = [item for item in models if item.get("cost_per_correct") is not None]
    if not candidates:
        return None
    return min(candidates, key=lambda item: float(item["cost_per_correct"]))


def _money(value: float | None) -> str:
    return "n/a" if value is None else f"${float(value):.6f}"


def _one_line(text: str, limit: int) -> str:
    clean = " ".join((text or "").split())
    return clean if len(clean) <= limit else f"{clean[: limit - 3]}..."
