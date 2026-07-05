from __future__ import annotations

from html import escape
from pathlib import Path

from harness.report.analytics import failure_rows
from harness.store import RunStore


def failures_markdown_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "failures.md"


def failures_html_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "failures.html"


def export_failures_markdown(run_id: str, runs_root: Path = Path("runs")) -> Path:
    rows = RunStore.open_existing(run_id, runs_root).rows()
    failures = failure_rows(rows)
    source = {row["row_id"]: row for row in rows}
    lines = [f"# Failure Gallery: {run_id}", ""]
    if not failures:
        lines.extend(["No failed or low-score rows.", ""])
    for row in failures:
        full = source.get(row["row_id"], row)
        lines.extend(
            [
                f"## {row['track']} / {row['task_id']} / {row['model_name']}",
                "",
                f"- Score: {float(row['score']):.3f}",
                f"- Passed: {'yes' if int(row['passed'] or 0) else 'no'}",
                f"- Repeat: {row['repeat']}",
                f"- Cost: ${float(row['cost_usd'] or 0):.6f}",
                "",
            ]
        )
        if row.get("artifact_path"):
            lines.extend([f"- Artifact: {row['artifact_path']}", ""])
        if row.get("error"):
            lines.extend(["### Error", "", _code_block(str(row["error"])), ""])
        lines.extend(["### Output", "", _code_block(full.get("text") or row.get("text_preview") or ""), ""])
    path = failures_markdown_path(run_id, runs_root)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def export_failures_html(run_id: str, runs_root: Path = Path("runs")) -> Path:
    rows = RunStore.open_existing(run_id, runs_root).rows()
    failures = failure_rows(rows)
    source = {row["row_id"]: row for row in rows}
    run_root = runs_root / run_id
    articles = []
    if not failures:
        articles.append("<p>No failed or low-score rows.</p>")
    for row in failures:
        full = source.get(row["row_id"], row)
        artifact = _relative_link(row.get("artifact_path") or "", run_root)
        artifact_html = f' · <a href="{escape(artifact)}">artifact</a>' if artifact else ""
        error_html = f"<h3>Error</h3><pre>{escape(str(row['error']))}</pre>" if row.get("error") else ""
        articles.append(
            "<article>"
            f"<h2>{escape(row['track'])} / {escape(row['task_id'])}</h2>"
            f"<p><strong>{escape(row['model_name'])}</strong> · repeat {int(row['repeat'])} · "
            f"score {float(row['score']):.3f} · {'passed' if int(row['passed'] or 0) else 'failed'} · "
            f"${float(row['cost_usd'] or 0):.6f}{artifact_html}</p>"
            f"{error_html}"
            f"<h3>Output</h3><pre>{escape(full.get('text') or row.get('text_preview') or '')}</pre>"
            "</article>"
        )
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(run_id)} failures</title>
  <style>
    body{{margin:0;font:14px system-ui,-apple-system,Segoe UI,sans-serif;background:#f6f7f9;color:#17202a}}
    header{{padding:20px 28px;background:#17202a;color:white}}
    main{{padding:20px 28px;display:grid;gap:16px}}
    article{{background:white;border:1px solid #d8dee6;border-radius:8px;padding:16px}}
    h1,h2,h3{{margin:0 0 10px}}
    p{{margin:0 0 12px;color:#44515f}}
    pre{{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f3f6;border:1px solid #d8dee6;border-radius:6px;padding:12px}}
  </style>
</head>
<body>
  <header><h1>Failure Gallery</h1><div>{escape(run_id)} · {len(failures)} rows</div></header>
  <main>{''.join(articles)}</main>
</body>
</html>"""
    path = failures_html_path(run_id, runs_root)
    path.write_text(html, encoding="utf-8")
    return path


def _code_block(text: str) -> str:
    return f"```\n{text}\n```"


def _relative_link(path_text: str, run_root: Path) -> str:
    if not path_text:
        return ""
    path = Path(path_text)
    try:
        return path.resolve().relative_to(run_root.resolve()).as_posix()
    except ValueError:
        return path_text
