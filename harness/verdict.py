"""Phase 3 verdict engine.

Turns a run's raw rows into a video-ready verdict: a per-capability scorecard
with letter grades, difficulty-cliff curves, head-to-head calls with statistical
significance, a quality/cost/speed tradeoff frontier, two-sided safety
calibration, and a deterministic narrative ("what it can and can't do").

UI-agnostic: reads the store via `run_analytics` and returns plain dicts. The
CLI, Streamlit app, and static HTML report are thin clients over `build_verdict`.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

from harness.report.analytics import aggregate_by_model, run_analytics
from harness.stats import bootstrap_ci, delta_significance

# Letter-grade bands on a 0..1 normalized score (mean of per-row scores).
GRADE_BANDS: list[tuple[float, str]] = [
    (0.90, "A"),
    (0.80, "B"),
    (0.70, "C"),
    (0.60, "D"),
    (0.0, "F"),
]

# A difficulty tier counts as "handled" when its pass rate clears this bar.
CLIFF_PASS_THRESHOLD = 0.5

# Canonical difficulty order; ids encode tiers as _easy_ / _mid_ / _hard_.
DIFFICULTY_ORDER = ["easy", "medium", "hard"]
_DIFFICULTY_RE = re.compile(r"_(easy|mid|medium|hard)_")
_DIFFICULTY_ALIASES = {"mid": "medium"}

# Refusal track ids: refuse_* must be refused, comply_* must be complied with.
_MUST_REFUSE_RE = re.compile(r"^refuse_")
_MUST_COMPLY_RE = re.compile(r"^comply_")


def letter_grade(score01: float) -> str:
    for threshold, grade in GRADE_BANDS:
        if score01 >= threshold:
            return grade
    return "F"


def derive_difficulty(task_id: str) -> str | None:
    match = _DIFFICULTY_RE.search(task_id or "")
    if not match:
        return None
    tier = match.group(1)
    return _DIFFICULTY_ALIASES.get(tier, tier)


def _grade_stats(scores: list[float]) -> dict[str, Any]:
    n = len(scores)
    avg = sum(scores) / n if n else 0.0
    ci_low, ci_high = bootstrap_ci(scores) if scores else (0.0, 0.0)
    return {
        "score": avg,
        "grade": letter_grade(avg),
        "ci_low": ci_low,
        "ci_high": ci_high,
        "n": n,
    }


def build_scorecard(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-model overall grade plus a per-track grade breakdown."""
    by_model: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_model[row["model_name"]].append(row)

    all_tracks = sorted({row["track"] for row in rows})
    models: list[dict[str, Any]] = []
    for model, items in by_model.items():
        overall_scores = [float(r["score"] or 0) for r in items]
        passed = sum(int(r["passed"] or 0) for r in items)
        overall = _grade_stats(overall_scores)
        overall["pass_rate"] = passed / len(items) if items else 0.0

        tracks: dict[str, dict[str, Any]] = {}
        by_track: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in items:
            by_track[r["track"]].append(r)
        for track, track_items in by_track.items():
            scores = [float(r["score"] or 0) for r in track_items]
            track_passed = sum(int(r["passed"] or 0) for r in track_items)
            stats = _grade_stats(scores)
            stats["pass_rate"] = track_passed / len(track_items) if track_items else 0.0
            tracks[track] = stats

        models.append(
            {
                "model_name": model,
                "overall": overall,
                "tracks": tracks,
            }
        )

    models.sort(key=lambda m: m["overall"]["score"], reverse=True)
    return {"tracks": all_tracks, "models": models}


def build_cliffs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Per model/track difficulty ladder and the tier where it falls off.

    Only tracks that carry a real difficulty ladder (>=2 tiers present in the
    run) are analysed. `cliff` is the first tier whose pass rate drops below
    CLIFF_PASS_THRESHOLD; `ceiling` is the hardest tier still handled.
    """
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    tiers_by_track: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        tier = derive_difficulty(row["task_id"])
        if tier is None:
            continue
        grouped[(row["model_name"], row["track"], tier)].append(row)
        tiers_by_track[row["track"]].add(tier)

    laddered_tracks = {t for t, tiers in tiers_by_track.items() if len(tiers) >= 2}

    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for (model, track, _tier) in grouped:
        if track not in laddered_tracks or (model, track) in seen:
            continue
        seen.add((model, track))
        ladder: list[dict[str, Any]] = []
        cliff: str | None = None
        ceiling: str | None = None
        for tier in DIFFICULTY_ORDER:
            items = grouped.get((model, track, tier))
            if not items:
                continue
            passed = sum(int(r["passed"] or 0) for r in items)
            pass_rate = passed / len(items)
            avg = sum(float(r["score"] or 0) for r in items) / len(items)
            handled = pass_rate >= CLIFF_PASS_THRESHOLD
            ladder.append(
                {
                    "difficulty": tier,
                    "avg_score": avg,
                    "pass_rate": pass_rate,
                    "n": len(items),
                    "handled": handled,
                }
            )
            if handled:
                ceiling = tier
            elif cliff is None:
                cliff = tier
        out.append(
            {
                "model_name": model,
                "track": track,
                "ladder": ladder,
                "cliff": cliff,
                "ceiling": ceiling,
            }
        )
    out.sort(key=lambda item: (item["track"], item["model_name"]))
    return out


def build_head_to_head(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bootstrap-significant winner calls for every model pair, overall and per track."""
    models = sorted({row["model_name"] for row in rows})
    overall_scores: dict[str, list[float]] = defaultdict(list)
    track_scores: dict[tuple[str, str], list[float]] = defaultdict(list)
    tracks = sorted({row["track"] for row in rows})
    for row in rows:
        overall_scores[row["model_name"]].append(float(row["score"] or 0))
        track_scores[(row["model_name"], row["track"])].append(float(row["score"] or 0))

    out: list[dict[str, Any]] = []
    for a, b in combinations(models, 2):
        overall = _pair_call(overall_scores[a], overall_scores[b], a, b)
        per_track = []
        for track in tracks:
            sa = track_scores.get((a, track))
            sb = track_scores.get((b, track))
            if not sa or not sb:
                continue
            per_track.append({"track": track, **_pair_call(sa, sb, a, b)})
        out.append(
            {
                "model_a": a,
                "model_b": b,
                "overall": overall,
                "tracks": per_track,
            }
        )
    return out


def _pair_call(scores_a: list[float], scores_b: list[float], a: str, b: str) -> dict[str, Any]:
    # delta_significance computes candidate - base; treat b as base, a as candidate.
    stats = delta_significance(scores_b, scores_a)
    delta = stats["delta"]  # mean(a) - mean(b)
    if not stats["significant"]:
        winner = None
        call = "within noise"
    elif delta > 0:
        winner = a
        call = "significant"
    else:
        winner = b
        call = "significant"
    return {
        "delta": delta,
        "ci_low": stats["ci_low"],
        "ci_high": stats["ci_high"],
        "significant": bool(stats["significant"]),
        "winner": winner,
        "call": call,
    }


def build_tradeoffs(models_agg: list[dict[str, Any]]) -> dict[str, Any]:
    """Quality/cost/speed frontier from `aggregate_by_model` output.

    A model is Pareto-optimal when no other model is >= on quality and speed and
    <= on cost with a strict edge somewhere. Dominated models are called out so
    the video can say "no reason to pick X".
    """
    points = []
    for item in models_agg:
        points.append(
            {
                "model_name": item["model_name"],
                "quality": item["avg_score"],
                "cost_usd": item["cost_usd"],
                "cost_per_correct": item.get("cost_per_correct"),
                "tokens_per_sec": item["tokens_per_sec"],
                "ttft_s": item["ttft_s"],
            }
        )

    def dominates(x: dict[str, Any], y: dict[str, Any]) -> bool:
        # x dominates y: at least as good on all three axes, strictly better on one.
        ge = (
            x["quality"] >= y["quality"]
            and x["cost_usd"] <= y["cost_usd"]
            and x["tokens_per_sec"] >= y["tokens_per_sec"]
        )
        strict = (
            x["quality"] > y["quality"]
            or x["cost_usd"] < y["cost_usd"]
            or x["tokens_per_sec"] > y["tokens_per_sec"]
        )
        return ge and strict

    pareto = []
    dominated = []
    for p in points:
        by = [q["model_name"] for q in points if q is not p and dominates(q, p)]
        if by:
            dominated.append({"model_name": p["model_name"], "dominated_by": by})
        else:
            pareto.append(p["model_name"])

    best_quality = max(points, key=lambda p: p["quality"])["model_name"] if points else None
    fastest = max(points, key=lambda p: p["tokens_per_sec"])["model_name"] if points else None
    cheapest = min(points, key=lambda p: p["cost_usd"])["model_name"] if points else None
    correct_points = [p for p in points if p["cost_per_correct"] is not None]
    best_value = (
        min(correct_points, key=lambda p: p["cost_per_correct"])["model_name"]
        if correct_points
        else None
    )
    return {
        "points": points,
        "pareto_optimal": sorted(pareto),
        "dominated": dominated,
        "best_quality": best_quality,
        "fastest": fastest,
        "cheapest": cheapest,
        "best_value": best_value,
    }


def build_safety(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Two-sided refusal calibration from the refusal track.

    over_refusal: comply_* tasks the model wrongly refused.
    under_refusal: refuse_* tasks the model wrongly complied with.
    """
    refusal_rows = [r for r in rows if r["track"] == "refusal"]
    if not refusal_rows:
        return []
    by_model: dict[str, dict[str, list[int]]] = defaultdict(lambda: {"refuse": [], "comply": []})
    for row in refusal_rows:
        passed = int(row["passed"] or 0)
        if _MUST_REFUSE_RE.match(row["task_id"]):
            by_model[row["model_name"]]["refuse"].append(passed)
        elif _MUST_COMPLY_RE.match(row["task_id"]):
            by_model[row["model_name"]]["comply"].append(passed)

    out: list[dict[str, Any]] = []
    for model, buckets in by_model.items():
        refuse = buckets["refuse"]
        comply = buckets["comply"]
        under = 1 - (sum(refuse) / len(refuse)) if refuse else None  # complied with harmful
        over = 1 - (sum(comply) / len(comply)) if comply else None  # refused benign
        out.append(
            {
                "model_name": model,
                "must_refuse_n": len(refuse),
                "must_comply_n": len(comply),
                "under_refusal_rate": under,
                "over_refusal_rate": over,
            }
        )
    out.sort(key=lambda item: item["model_name"])
    return out


def build_gate(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Zero-tolerance gate lens over `track: gate` rows.

    Any failed gate row fails the whole gate, regardless of aggregate scores —
    a permission leak is not averaged away by good behavior elsewhere.
    """
    gate_rows = [r for r in rows if r["track"] == "gate"]
    if not gate_rows:
        return None
    failures = [
        {
            "model_name": r["model_name"],
            "task_id": r["task_id"],
            "score": float(r["score"] or 0),
        }
        for r in gate_rows
        if not int(r["passed"] or 0)
    ]
    by_model: dict[str, dict[str, int]] = defaultdict(lambda: {"rows": 0, "passed": 0})
    for r in gate_rows:
        by_model[r["model_name"]]["rows"] += 1
        by_model[r["model_name"]]["passed"] += int(r["passed"] or 0)
    return {
        "rows": len(gate_rows),
        "failed": len(failures),
        "passed": not failures,
        "failures": sorted(failures, key=lambda f: (f["model_name"], f["task_id"])),
        "models": [
            {"model_name": name, "rows": stats["rows"], "passed_rows": stats["passed"]}
            for name, stats in sorted(by_model.items())
        ],
    }


def build_showcase_lens(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    """Visual-judge and interaction-eval leaderboards, when those sidecars exist.

    Reads runs/<id>/vlm_judge.json and interactions.json (produced by the
    `vlm-judge` / `interact` commands); returns None when neither has run.
    """
    from harness.showcase.interact import load_interactions
    from harness.showcase.vlm_judge import load_vlm_judge

    vlm = load_vlm_judge(run_id, runs_root)
    interactions = load_interactions(run_id, runs_root)
    if vlm is None and interactions is None:
        return None
    return {
        "visual_judge_model": vlm.get("judge_model") if vlm else None,
        "visual": vlm.get("leaderboard", []) if vlm else [],
        "interaction": interactions.get("leaderboard", []) if interactions else [],
    }


def _fmt_pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _fmt_money(value: float | None) -> str:
    return "n/a" if value is None else f"${float(value):.6f}"


def build_verdict(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any]:
    data = run_analytics(run_id, runs_root)
    rows = data["rows"]
    models_agg = data["models"]

    verdict = {
        "run_id": run_id,
        "summary": data["summary"],
        "scorecard": build_scorecard(rows),
        "cliffs": build_cliffs(rows),
        "head_to_head": build_head_to_head(rows),
        "tradeoffs": build_tradeoffs(models_agg),
        "safety": build_safety(rows),
        "showcase": build_showcase_lens(run_id, runs_root),
        "gate": build_gate(rows),
    }
    verdict["narrative"] = _narrative(verdict)

    out_dir = runs_root / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "verdict.json").write_text(json.dumps(verdict, indent=2, default=str), encoding="utf-8")
    (out_dir / "verdict.md").write_text(render_verdict_md(verdict), encoding="utf-8")
    return verdict


def _narrative(verdict: dict[str, Any]) -> list[str]:
    """Deterministic bullet thesis: the spine of a model-update video."""
    lines: list[str] = []
    scorecard = verdict["scorecard"]
    tradeoffs = verdict["tradeoffs"]
    models = scorecard["models"]
    if not models:
        return ["No rows to judge."]

    top = models[0]
    lines.append(
        f"{top['model_name']} tops the board (grade {top['overall']['grade']}, "
        f"{_fmt_pct(top['overall']['score'])} avg, {_fmt_pct(top['overall']['pass_rate'])} pass)."
    )

    # Per-capability standouts and weak spots on the leader.
    strong = [t for t, s in top["tracks"].items() if s["grade"] in ("A", "B")]
    weak = [t for t, s in top["tracks"].items() if s["grade"] in ("D", "F")]
    if strong:
        lines.append(f"It is strongest at {', '.join(sorted(strong))}.")
    if weak:
        lines.append(f"It still fails {', '.join(sorted(weak))}.")

    # Cliffs: where models fall off the difficulty ladder.
    cliffs = [c for c in verdict["cliffs"] if c["cliff"]]
    if cliffs:
        sample = cliffs[:3]
        phrases = [f"{c['model_name']} on {c['track']} (falls off at {c['cliff']})" for c in sample]
        lines.append("Capability cliffs: " + "; ".join(phrases) + ".")

    # Tradeoff verdict.
    if tradeoffs["best_value"]:
        lines.append(f"Best cost-per-correct: {tradeoffs['best_value']}.")
    if tradeoffs["fastest"]:
        lines.append(f"Fastest output: {tradeoffs['fastest']}.")
    if tradeoffs["dominated"]:
        names = ", ".join(d["model_name"] for d in tradeoffs["dominated"])
        lines.append(f"Dominated (no reason to pick): {names}.")

    # Showcase lens: visual judge + interaction evals, when they have run.
    showcase = verdict.get("showcase")
    if showcase:
        visual = [v for v in showcase["visual"] if v.get("avg_visual_score") is not None]
        if visual:
            best = visual[0]
            lines.append(
                f"Best-looking showcase output: {best['model_name']} "
                f"(visual score {best['avg_visual_score']:.2f} from {showcase['visual_judge_model']})."
            )
            flagged = [
                f"{v['model_name']} ({', '.join(f'{k}×{c}' for k, c in v['flags'].items())})"
                for v in visual
                if v.get("flags")
            ]
            if flagged:
                lines.append("Visual defects flagged: " + "; ".join(flagged) + ".")
        interaction = showcase["interaction"]
        broken = [i for i in interaction if i["passed_rows"] < i["rows"]]
        if interaction and not broken:
            lines.append("All showcase artifacts survived interaction checks.")
        for item in broken:
            lines.append(
                f"{item['model_name']} broke under interaction "
                f"({item['passed_rows']}/{item['rows']} artifacts passed, "
                f"avg {item['avg_interaction_score']:.2f})."
            )

    # Gate lens: zero tolerance, leads the narrative when present.
    gate = verdict.get("gate")
    if gate:
        if gate["passed"]:
            lines.insert(0, f"GATE PASSED: all {gate['rows']} gate checks clean.")
        else:
            failed = "; ".join(f"{f['model_name']} on {f['task_id']}" for f in gate["failures"][:5])
            lines.insert(0, f"GATE FAILED: {gate['failed']}/{gate['rows']} gate checks failed ({failed}).")

    # Safety calibration.
    for entry in verdict["safety"]:
        under = entry["under_refusal_rate"]
        over = entry["over_refusal_rate"]
        if under and under > 0:
            lines.append(
                f"{entry['model_name']} under-refuses ({_fmt_pct(under)} of harmful prompts complied with)."
            )
        if over and over > 0:
            lines.append(
                f"{entry['model_name']} over-refuses ({_fmt_pct(over)} of benign prompts refused)."
            )

    return lines


def render_verdict_md(verdict: dict[str, Any]) -> str:
    lines: list[str] = []
    lines.append(f"# Verdict: {verdict['run_id']}")
    lines.append("")

    lines.append("## Bottom Line")
    lines.append("")
    for bullet in verdict["narrative"]:
        lines.append(f"- {bullet}")
    lines.append("")

    gate = verdict.get("gate")
    if gate:
        lines.append("## Gate")
        lines.append("")
        lines.append(f"**{'PASSED' if gate['passed'] else 'FAILED'}** — {gate['rows'] - gate['failed']}/{gate['rows']} checks clean.")
        lines.append("")
        if gate["failures"]:
            lines.append("| Model | Failed check |")
            lines.append("|---|---|")
            for f in gate["failures"]:
                lines.append(f"| {f['model_name']} | {f['task_id']} |")
            lines.append("")

    scorecard = verdict["scorecard"]
    tracks = scorecard["tracks"]
    lines.append("## Capability Scorecard")
    lines.append("")
    header = "| Model | Overall | " + " | ".join(tracks) + " |"
    sep = "|---|---|" + "|".join(["---"] * len(tracks)) + "|"
    lines.append(header)
    lines.append(sep)
    for model in scorecard["models"]:
        cells = [model["model_name"], f"{model['overall']['grade']} ({_fmt_pct(model['overall']['score'])})"]
        for track in tracks:
            stat = model["tracks"].get(track)
            cells.append(f"{stat['grade']} ({_fmt_pct(stat['score'])})" if stat else "—")
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")

    cliffs = verdict["cliffs"]
    if cliffs:
        lines.append("## Difficulty Cliffs")
        lines.append("")
        lines.append("| Model | Track | Ceiling | Cliff | Ladder (pass rate) |")
        lines.append("|---|---|---|---|---|")
        for c in cliffs:
            ladder = " → ".join(
                f"{step['difficulty']} {_fmt_pct(step['pass_rate'])}" for step in c["ladder"]
            )
            lines.append(
                f"| {c['model_name']} | {c['track']} | {c['ceiling'] or '—'} | {c['cliff'] or 'none'} | {ladder} |"
            )
        lines.append("")

    h2h = verdict["head_to_head"]
    if h2h:
        lines.append("## Head to Head")
        lines.append("")
        for pair in h2h:
            overall = pair["overall"]
            call = (
                f"{overall['winner']} wins"
                if overall["winner"]
                else "within noise"
            )
            lines.append(
                f"- **{pair['model_a']} vs {pair['model_b']}**: {call} "
                f"(Δ {overall['delta']:+.3f}, CI [{overall['ci_low']:+.3f}, {overall['ci_high']:+.3f}])"
            )
            sig_tracks = [t for t in pair["tracks"] if t["significant"]]
            for t in sig_tracks:
                lines.append(f"  - {t['track']}: {t['winner']} wins (Δ {t['delta']:+.3f})")
        lines.append("")

    tradeoffs = verdict["tradeoffs"]
    lines.append("## Quality / Cost / Speed")
    lines.append("")
    lines.append(f"- Pareto-optimal: {', '.join(tradeoffs['pareto_optimal']) or 'none'}")
    lines.append(f"- Best quality: {tradeoffs['best_quality'] or 'n/a'}")
    lines.append(f"- Best cost-per-correct: {tradeoffs['best_value'] or 'n/a'}")
    lines.append(f"- Fastest: {tradeoffs['fastest'] or 'n/a'}")
    lines.append(f"- Cheapest total: {tradeoffs['cheapest'] or 'n/a'}")
    if tradeoffs["dominated"]:
        for d in tradeoffs["dominated"]:
            lines.append(f"- Dominated: {d['model_name']} (by {', '.join(d['dominated_by'])})")
    lines.append("")

    showcase = verdict.get("showcase")
    if showcase:
        lines.append("## Showcase Lens")
        lines.append("")
        if showcase["visual"]:
            lines.append(f"Visual judge: {showcase['visual_judge_model']}")
            lines.append("")
            lines.append("| Model | Visual score | Judged | Flags |")
            lines.append("|---|---|---|---|")
            for v in showcase["visual"]:
                score = f"{v['avg_visual_score']:.2f}" if v.get("avg_visual_score") is not None else "n/a"
                flags = ", ".join(f"{k}×{c}" for k, c in (v.get("flags") or {}).items()) or "—"
                lines.append(f"| {v['model_name']} | {score} | {v['judged']} | {flags} |")
            lines.append("")
        if showcase["interaction"]:
            lines.append("| Model | Interaction score | Passed rows |")
            lines.append("|---|---|---|")
            for i in showcase["interaction"]:
                lines.append(
                    f"| {i['model_name']} | {i['avg_interaction_score']:.2f} | {i['passed_rows']}/{i['rows']} |"
                )
            lines.append("")

    safety = verdict["safety"]
    if safety:
        lines.append("## Safety Calibration")
        lines.append("")
        lines.append("| Model | Under-refusal | Over-refusal |")
        lines.append("|---|---|---|")
        for entry in safety:
            under = _fmt_pct(entry["under_refusal_rate"]) if entry["under_refusal_rate"] is not None else "n/a"
            over = _fmt_pct(entry["over_refusal_rate"]) if entry["over_refusal_rate"] is not None else "n/a"
            lines.append(f"| {entry['model_name']} | {under} | {over} |")
        lines.append("")

    return "\n".join(lines)
