from __future__ import annotations

from html import escape
import math
from pathlib import Path
from typing import Any

from harness.report.analytics import aggregate_by_model, aggregate_by_model_track
from harness.report.theme import CHART_PALETTE, COLORS, svg_style


def _svg_frame(width: int, height: int, body: str) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img">'
        f"{svg_style()}"
        f"{body}</svg>"
    )


def _write_quality_cost(path: Path, agg: list[dict[str, Any]]) -> None:
    width, height = 900, 520
    left, right, top, bottom = 72, 34, 50, 74
    plot_w = width - left - right
    plot_h = height - top - bottom
    max_cost = max([a["cost_usd"] for a in agg] + [0.001])
    parts = [
        f'<rect width="100%" height="100%" fill="{COLORS["surface"]}"/>',
        '<text class="title" x="24" y="28">Quality vs cost</text>',
    ]
    for i in range(6):
        y = top + plot_h - (plot_h * i / 5)
        parts.append(f'<line class="grid" x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}"/>')
        parts.append(f'<text class="label" x="16" y="{y + 4:.1f}">{i / 5:.1f}</text>')
    parts.append(f'<line class="axis" x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}"/>')
    parts.append(f'<line class="axis" x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}"/>')
    for item in agg:
        x = left + (item["cost_usd"] / max_cost) * plot_w
        y = top + plot_h - (item["avg_score"] * plot_h)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{COLORS["primary"]}"/>')
        parts.append(
            f'<text class="label" x="{min(x + 9, width - 220):.1f}" y="{max(y - 8, 18):.1f}">'
            f'{escape(item["model_name"])}</text>'
        )
    parts.append(f'<text class="label" x="{left}" y="{height - 24}">Cost USD, max ${max_cost:.6f}</text>')
    parts.append(f'<text class="label" transform="translate(18 {top + 220}) rotate(-90)">Average score</text>')
    path.write_text(_svg_frame(width, height, "".join(parts)), encoding="utf-8")


def _write_speed(path: Path, agg: list[dict[str, Any]]) -> None:
    width = 900
    row_h = 34
    height = max(220, 80 + row_h * len(agg))
    left, right, top = 250, 34, 50
    bar_w = width - left - right
    max_speed = max([a["tokens_per_sec"] for a in agg] + [1.0])
    parts = [
        f'<rect width="100%" height="100%" fill="{COLORS["surface"]}"/>',
        '<text class="title" x="24" y="28">Output speed</text>',
    ]
    for index, item in enumerate(agg):
        y = top + index * row_h
        w = (item["tokens_per_sec"] / max_speed) * bar_w
        parts.append(f'<text class="label" x="24" y="{y + 18}">{escape(item["model_name"])}</text>')
        parts.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="22" rx="4" fill="{COLORS["primary"]}"/>')
        parts.append(f'<text class="label" x="{left + w + 8:.1f}" y="{y + 16}">{item["tokens_per_sec"]:.1f}</text>')
    parts.append(f'<text class="label" x="{left}" y="{height - 24}">Output tokens / second</text>')
    path.write_text(_svg_frame(width, height, "".join(parts)), encoding="utf-8")


def _write_cost_per_correct(path: Path, agg: list[dict[str, Any]]) -> None:
    items = [item for item in agg if item["cost_per_correct"] is not None]
    width = 900
    row_h = 34
    height = max(220, 80 + row_h * len(items))
    left, right, top = 250, 34, 50
    bar_w = width - left - right
    max_cost = max([float(a["cost_per_correct"] or 0) for a in items] + [0.001])
    parts = [
        f'<rect width="100%" height="100%" fill="{COLORS["surface"]}"/>',
        '<text class="title" x="24" y="28">Cost per correct answer</text>',
    ]
    for index, item in enumerate(items):
        y = top + index * row_h
        value = float(item["cost_per_correct"] or 0)
        w = (value / max_cost) * bar_w
        parts.append(f'<text class="label" x="24" y="{y + 18}">{escape(item["model_name"])}</text>')
        parts.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="22" rx="4" fill="{COLORS["neutral_bar"]}"/>')
        parts.append(f'<text class="label" x="{left + w + 8:.1f}" y="{y + 16}">${value:.6f}</text>')
    parts.append(f'<text class="label" x="{left}" y="{height - 24}">Lower is better</text>')
    path.write_text(_svg_frame(width, height, "".join(parts)), encoding="utf-8")


def _write_reliability(path: Path, agg: list[dict[str, Any]]) -> None:
    width = 900
    row_h = 34
    height = max(220, 80 + row_h * len(agg))
    left, right, top = 250, 34, 50
    bar_w = width - left - right
    max_stdev = max([float(a.get("score_stdev") or 0) for a in agg] + [0.01])
    parts = [
        f'<rect width="100%" height="100%" fill="{COLORS["surface"]}"/>',
        '<text class="title" x="24" y="28">Score variance</text>',
    ]
    for index, item in enumerate(agg):
        y = top + index * row_h
        value = float(item.get("score_stdev") or 0)
        w = (value / max_stdev) * bar_w
        parts.append(f'<text class="label" x="24" y="{y + 18}">{escape(item["model_name"])}</text>')
        parts.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="22" rx="4" fill="{COLORS["variance"]}"/>')
        parts.append(f'<text class="label" x="{left + w + 8:.1f}" y="{y + 16}">{value:.3f}</text>')
    parts.append(f'<text class="label" x="{left}" y="{height - 24}">Lower is more consistent</text>')
    path.write_text(_svg_frame(width, height, "".join(parts)), encoding="utf-8")


def _write_capability_radar(path: Path, rows: list[dict[str, Any]]) -> None:
    capability = aggregate_by_model_track(rows)
    tracks = sorted({item["track"] for item in capability})
    models = sorted({item["model_name"] for item in capability})
    if len(tracks) < 3 or not models:
        return

    width, height = 900, 620
    cx, cy = 430, 300
    radius = 210
    palette = CHART_PALETTE
    values = {
        (item["model_name"], item["track"]): float(item["avg_score"] or 0)
        for item in capability
    }
    parts = [
        f'<rect width="100%" height="100%" fill="{COLORS["surface"]}"/>',
        '<text class="title" x="24" y="28">Capability by track</text>',
    ]

    for step in range(1, 6):
        r = radius * step / 5
        points = []
        for index, _track in enumerate(tracks):
            angle = (2 * math.pi * index / len(tracks)) - (math.pi / 2)
            points.append(f"{cx + math.cos(angle) * r:.1f},{cy + math.sin(angle) * r:.1f}")
        parts.append(f'<polygon points="{" ".join(points)}" fill="none" stroke="{COLORS["border_subtle"]}" stroke-width="1"/>')
        parts.append(f'<text class="label" x="{cx + 6}" y="{cy - r + 4:.1f}">{step / 5:.1f}</text>')

    for index, track in enumerate(tracks):
        angle = (2 * math.pi * index / len(tracks)) - (math.pi / 2)
        x = cx + math.cos(angle) * radius
        y = cy + math.sin(angle) * radius
        label_x = cx + math.cos(angle) * (radius + 24)
        label_y = cy + math.sin(angle) * (radius + 24)
        anchor = "middle"
        if label_x < cx - 20:
            anchor = "end"
        elif label_x > cx + 20:
            anchor = "start"
        parts.append(f'<line class="axis" x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="label" text-anchor="{anchor}" x="{label_x:.1f}" y="{label_y + 4:.1f}">'
            f"{escape(track)}</text>"
        )

    for model_index, model in enumerate(models[:6]):
        color = palette[model_index % len(palette)]
        points = []
        for index, track in enumerate(tracks):
            score = max(0.0, min(1.0, values.get((model, track), 0.0)))
            angle = (2 * math.pi * index / len(tracks)) - (math.pi / 2)
            points.append(f"{cx + math.cos(angle) * radius * score:.1f},{cy + math.sin(angle) * radius * score:.1f}")
        parts.append(
            f'<polygon points="{" ".join(points)}" fill="{color}" fill-opacity="0.12" '
            f'stroke="{color}" stroke-width="2"/>'
        )

    legend_x, legend_y = 670, 92
    for index, model in enumerate(models[:6]):
        y = legend_y + index * 28
        color = palette[index % len(palette)]
        parts.append(f'<rect x="{legend_x}" y="{y - 12}" width="14" height="14" rx="3" fill="{color}"/>')
        parts.append(f'<text class="label" x="{legend_x + 22}" y="{y}">{escape(model)}</text>')
    if len(models) > 6:
        parts.append(f'<text class="label" x="{legend_x}" y="{legend_y + 6 * 28}">+{len(models) - 6} more models</text>')

    path.write_text(_svg_frame(width, height, "".join(parts)), encoding="utf-8")


def write_charts(rows: list[dict[str, Any]], out_dir: Path) -> dict[str, str]:
    charts = out_dir / "charts"
    charts.mkdir(exist_ok=True)
    for stale in charts.glob("*"):
        if stale.is_file():
            stale.unlink()
    agg = aggregate_by_model(rows)
    if not agg:
        return {}

    scatter = charts / "quality_cost.svg"
    speed = charts / "speed.svg"
    cost_per_correct = charts / "cost_per_correct.svg"
    reliability = charts / "reliability.svg"
    capability = charts / "capability_radar.svg"
    _write_quality_cost(scatter, agg)
    _write_speed(speed, agg)
    _write_cost_per_correct(cost_per_correct, agg)
    _write_reliability(reliability, agg)
    _write_capability_radar(capability, rows)

    out = {
        "quality_cost": str(scatter),
        "speed": str(speed),
        "cost_per_correct": str(cost_per_correct),
        "reliability": str(reliability),
    }
    if capability.exists():
        out["capability_radar"] = str(capability)
    return out
