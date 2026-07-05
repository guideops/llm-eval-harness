from __future__ import annotations

from html import escape
from pathlib import Path
import re
from typing import Any

from harness.report.analytics import load_run_metadata
from harness.store import RunStore


def transcript_markdown_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "transcripts.md"


def transcript_html_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "transcripts.html"


def export_transcripts_markdown(run_id: str, runs_root: Path = Path("runs")) -> Path:
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    prompts = _task_prompts(run_id, runs_root)
    lines = [f"# Transcripts: {run_id}", ""]
    for row in rows:
        lines.extend(
            [
                f"## {row['track']} / {row['task_id']} / {row['model_name']} / repeat {row['repeat']}",
                "",
                f"- Score: {float(row['score']):.3f}",
                f"- Passed: {'yes' if int(row['passed'] or 0) else 'no'}",
                f"- Cost: ${float(row['cost_usd'] or 0):.6f}",
                f"- TTFT: {float(row['ttft_s'] or 0):.3f}s",
                f"- Tokens/sec: {float(row['tokens_per_sec'] or 0):.1f}",
                "",
            ]
        )
        if row.get("artifact_path"):
            lines.extend([f"- Artifact: {row['artifact_path']}", ""])
        if row.get("error"):
            lines.extend(["### Error", "", _code_block(str(row["error"])), ""])
        prompt = prompts.get(row["task_id"], "")
        if prompt:
            lines.extend(["### Prompt", "", _code_block(prompt), ""])
        lines.extend(["### Output", "", _code_block(row.get("text") or ""), ""])
    path = transcript_markdown_path(run_id, runs_root)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def export_transcripts_html(run_id: str, runs_root: Path = Path("runs")) -> Path:
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    prompts = _task_prompts(run_id, runs_root)
    run_root = runs_root / run_id
    parts = []
    for row in rows:
        artifact = _relative_link(row.get("artifact_path") or "", run_root)
        artifact_html = f'<a href="{escape(artifact)}">artifact</a>' if artifact else ""
        prompt = prompts.get(row["task_id"], "")
        parts.append(
            "<article>"
            f"<h2>{escape(row['track'])} / {escape(row['task_id'])}</h2>"
            f"<p><strong>{escape(row['model_name'])}</strong> · repeat {int(row['repeat'])} · "
            f"score {float(row['score']):.3f} · {'passed' if int(row['passed'] or 0) else 'failed'} · "
            f"${float(row['cost_usd'] or 0):.6f} · {float(row['tokens_per_sec'] or 0):.1f} tok/s "
            f"{artifact_html}</p>"
            + (f"<h3>Error</h3><pre>{escape(str(row['error']))}</pre>" if row.get("error") else "")
            + (f"<h3>Prompt</h3><pre>{escape(prompt)}</pre>" if prompt else "")
            + f"<h3>Output</h3><pre>{escape(row.get('text') or '')}</pre>"
            "</article>"
        )
    html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(run_id)} transcripts</title>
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
  <header><h1>Transcripts</h1><div>{escape(run_id)} · {len(rows)} rows</div></header>
  <main>{''.join(parts)}</main>
</body>
</html>"""
    path = transcript_html_path(run_id, runs_root)
    path.write_text(html, encoding="utf-8")
    return path


def _task_prompts(run_id: str, runs_root: Path) -> dict[str, str]:
    metadata = load_run_metadata(run_id, runs_root) or {}
    suite = metadata.get("suite") or {}
    tasks = suite.get("tasks") or []
    return {
        str(task.get("id")): str(task.get("prompt") or "")
        for task in tasks
        if isinstance(task, dict) and task.get("id")
    }


def _code_block(text: str) -> str:
    longest = max((len(match.group(0)) for match in re.finditer(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}\n{text}\n{fence}"


def _relative_link(path_text: str, run_root: Path) -> str:
    if not path_text:
        return ""
    path = Path(path_text)
    try:
        return path.resolve().relative_to(run_root.resolve()).as_posix()
    except ValueError:
        return path_text
