from __future__ import annotations

import csv
from html import escape
import io
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

from harness.store import RunStore


REVIEW_COLUMNS = [
    "row_id",
    "track",
    "task_id",
    "model_name",
    "repeat",
    "score",
    "passed",
    "human_score",
    "human_pick",
    "notes",
    "artifact_path",
    "text_preview",
]


def labels_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "human_labels.json"


def review_sheet_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "review.csv"


def review_html_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "review.html"


def load_human_labels(run_id: str, runs_root: Path = Path("runs")) -> dict[str, dict[str, Any]]:
    path = labels_path(run_id, runs_root)
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return {str(k): dict(v) for k, v in data.items() if isinstance(v, dict)}


def review_rows(run_id: str, runs_root: Path = Path("runs")) -> list[dict[str, Any]]:
    store = RunStore.open_existing(run_id, runs_root)
    labels = load_human_labels(run_id, runs_root)
    out: list[dict[str, Any]] = []
    for row in store.rows():
        label = labels.get(row["row_id"], {})
        text = (row.get("text") or "").replace("\r", " ").replace("\n", " ").strip()
        if len(text) > 500:
            text = f"{text[:497]}..."
        out.append(
            {
                "row_id": row["row_id"],
                "track": row["track"],
                "task_id": row["task_id"],
                "model_name": row["model_name"],
                "repeat": row["repeat"],
                "score": row["score"],
                "passed": row["passed"],
                "human_score": label.get("human_score", ""),
                "human_pick": label.get("human_pick", ""),
                "notes": label.get("notes", ""),
                "artifact_path": row.get("artifact_path") or "",
                "text_preview": text,
            }
        )
    return out


def review_summary(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any]:
    rows = review_rows(run_id, runs_root)
    scored = [row for row in rows if row["human_score"] not in ("", None)]
    picked = [row for row in rows if row["human_pick"] is True]
    by_model: dict[str, dict[str, Any]] = {}
    for row in scored:
        model = row["model_name"]
        entry = by_model.setdefault(model, {"model_name": model, "human_scores": [], "human_picks": 0})
        entry["human_scores"].append(float(row["human_score"]))
    for row in picked:
        model = row["model_name"]
        entry = by_model.setdefault(model, {"model_name": model, "human_scores": [], "human_picks": 0})
        entry["human_picks"] += 1

    models = []
    for entry in by_model.values():
        scores = entry.pop("human_scores")
        entry["human_avg_score"] = sum(scores) / len(scores) if scores else None
        entry["human_scored_rows"] = len(scores)
        entry["notes"] = sum(1 for row in rows if row["model_name"] == entry["model_name"] and row.get("notes"))
        models.append(entry)

    return {
        "total_labels": len(load_human_labels(run_id, runs_root)),
        "scored_rows": len(scored),
        "picked_rows": len(picked),
        "noted_rows": sum(1 for row in rows if row.get("notes")),
        "models": sorted(
            models,
            key=lambda item: (
                item["human_picks"],
                item["human_avg_score"] if item["human_avg_score"] is not None else -1,
            ),
            reverse=True,
        ),
        "picks": picked,
    }


def export_review_csv(run_id: str, runs_root: Path = Path("runs")) -> Path:
    path = review_sheet_path(run_id, runs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = review_rows(run_id, runs_root)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def export_review_html(run_id: str, runs_root: Path = Path("runs")) -> Path:
    path = review_html_path(run_id, runs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = review_rows(run_id, runs_root)
    run_root = runs_root / run_id
    body_rows = []
    for row in rows:
        artifact = _relative_link(row.get("artifact_path") or "", run_root)
        artifact_html = f'<a href="{escape(artifact)}">artifact</a>' if artifact else ""
        pick = "yes" if row["human_pick"] is True else ("no" if row["human_pick"] is False else "")
        body_rows.append(
            "<tr>"
            f"<td><code>{escape(row['row_id'])}</code></td>"
            f"<td>{escape(str(row['track']))}</td>"
            f"<td>{escape(str(row['task_id']))}</td>"
            f"<td>{escape(str(row['model_name']))}</td>"
            f"<td>{escape(str(row['repeat']))}</td>"
            f"<td>{float(row['score']):.3f}</td>"
            f"<td>{'yes' if int(row['passed'] or 0) else 'no'}</td>"
            f"<td>{escape(str(row['human_score']))}</td>"
            f"<td>{escape(pick)}</td>"
            f"<td>{escape(str(row['notes']))}</td>"
            f"<td>{artifact_html}</td>"
            f"<td class=\"preview\">{escape(str(row['text_preview']))}</td>"
            "</tr>"
        )

    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(run_id)} review sheet</title>
  <style>
    body{{margin:0;font:14px system-ui,-apple-system,Segoe UI,sans-serif;background:#f6f7f9;color:#17202a}}
    header{{padding:20px 28px;background:#17202a;color:white}}
    main{{padding:20px 28px}}
    table{{border-collapse:collapse;width:100%;background:white;border:1px solid #d8dee6}}
    th,td{{border-bottom:1px solid #e6ebf0;padding:8px;text-align:left;vertical-align:top}}
    th{{position:sticky;top:0;background:#eef1f4;color:#44515f;z-index:1}}
    code{{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}}
    .preview{{max-width:56ch;line-height:1.4}}
    .muted{{color:#647282}}
  </style>
</head>
<body>
  <header>
    <h1>Human Review Sheet</h1>
    <div>{escape(run_id)} · {len(rows)} rows</div>
  </header>
  <main>
    <p class="muted">Fill editable labels in review.csv, then merge with <code>python -m harness.cli review-merge --run {escape(run_id)} review.csv</code>.</p>
    <table>
      <thead>
        <tr>
          <th>Row</th><th>Track</th><th>Task</th><th>Model</th><th>Repeat</th><th>Score</th><th>Passed</th>
          <th>Human score</th><th>Pick</th><th>Notes</th><th>Artifact</th><th>Preview</th>
        </tr>
      </thead>
      <tbody>{''.join(body_rows)}</tbody>
    </table>
  </main>
</body>
</html>"""
    path.write_text(html, encoding="utf-8")
    return path


def merge_review_csv(run_id: str, csv_path: Path, runs_root: Path = Path("runs")) -> Path:
    text = csv_path.read_text(encoding="utf-8")
    return merge_review_csv_text(run_id, text, runs_root)


def merge_review_csv_text(run_id: str, csv_text: str, runs_root: Path = Path("runs")) -> Path:
    reader = csv.DictReader(io.StringIO(csv_text))
    return _merge_rows(run_id, reader, runs_root)


def _merge_rows(run_id: str, rows: Iterable[dict[str, Any]], runs_root: Path) -> Path:
    known_rows = {row["row_id"] for row in RunStore.open_existing(run_id, runs_root).rows()}
    labels = load_human_labels(run_id, runs_root)
    now = datetime.now(UTC).isoformat()

    for row in rows:
        row_id = str(row.get("row_id") or "").strip()
        if not row_id or row_id not in known_rows:
            continue

        human_score = _parse_score(row.get("human_score"))
        human_pick = _parse_pick(row.get("human_pick"))
        notes = str(row.get("notes") or "").strip()
        current = labels.get(row_id, {})

        if human_score is not None:
            current["human_score"] = human_score
        elif "human_score" in row and str(row.get("human_score") or "").strip() == "":
            current.pop("human_score", None)

        if human_pick is not None:
            current["human_pick"] = human_pick
        elif "human_pick" in row and str(row.get("human_pick") or "").strip() == "":
            current.pop("human_pick", None)

        if notes:
            current["notes"] = notes
        elif "notes" in row:
            current.pop("notes", None)

        if current:
            current["updated_at_utc"] = now
            labels[row_id] = current
        else:
            labels.pop(row_id, None)

    path = labels_path(run_id, runs_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(labels, indent=2, sort_keys=True), encoding="utf-8")
    export_review_csv(run_id, runs_root)
    return path


def _parse_score(value: Any) -> float | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    score = float(raw)
    if score < 0 or score > 1:
        raise ValueError("human_score must be between 0 and 1")
    return score


def _parse_pick(value: Any) -> bool | None:
    raw = str(value or "").strip().lower()
    if not raw:
        return None
    if raw in {"1", "true", "yes", "y", "pick", "winner", "x"}:
        return True
    if raw in {"0", "false", "no", "n"}:
        return False
    raise ValueError("human_pick must be blank, true/false, yes/no, 1/0, or x")


def _relative_link(path_text: str, run_root: Path) -> str:
    if not path_text:
        return ""
    path = Path(path_text)
    try:
        return path.resolve().relative_to(run_root.resolve()).as_posix()
    except ValueError:
        return path_text
