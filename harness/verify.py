from __future__ import annotations

import asyncio
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.config import ROOT
from harness.preflight import preflight_suite
from harness.report.brief import build_brief
from harness.report.static_html import build_report
from harness.runner import run_suite
from harness.store import RunStore
from harness.transcripts import export_transcripts_html, export_transcripts_markdown


GUARD_PATTERNS = [
    (
        Path("harness/providers/anthropic_native.py"),
        re.compile(r"budget_tokens|temperature=|top_p|top_k|claude-[a-z0-9-]+-20"),
        "Anthropic native provider must avoid stale SDK params and date-suffixed Claude IDs.",
    ),
    (
        Path("harness/models.yaml"),
        re.compile(r"claude-[a-z0-9-]+-20"),
        "Model config must avoid date-suffixed Claude IDs.",
    ),
    (
        Path("harness/providers/openrouter.py"),
        re.compile(r"include_usage|extra_body\s*=\s*\{\s*[\"']usage"),
        "OpenRouter provider must avoid deprecated streamed usage flags.",
    ),
]


def verify_v1(
    suite_path: Path = Path("suites/smoke.yaml"),
    run_id: str | None = None,
    runs_root: Path = Path("runs"),
    run_tests: bool = True,
) -> dict[str, Any]:
    run_id = run_id or f"verify-v1-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    steps: list[dict[str, Any]] = []

    _record(steps, "guard_greps", *_check_guards())

    if run_tests:
        _record(steps, "pytest", *_run_pytest())
    else:
        _record(steps, "pytest", True, "skipped")

    preflight = preflight_suite(suite_path, mock=True)
    _record(
        steps,
        "mock_preflight",
        bool(preflight["ok"]),
        f"{preflight['expected_rows']} expected rows; {len(preflight['warnings'])} warnings",
    )

    if preflight["ok"]:
        try:
            actual_run_id = asyncio.run(
                run_suite(
                    suite_path,
                    mock=True,
                    force=True,
                    run_id=run_id,
                    runs_root=runs_root,
                )
            )
            _record(steps, "mock_run", actual_run_id == run_id, actual_run_id)
        except Exception as exc:
            _record(steps, "mock_run", False, str(exc))

    store_path = runs_root / run_id / "results.sqlite"
    if store_path.exists():
        store = RunStore.open_existing(run_id, runs_root)
        rows = store.rows()
        expected_rows = int(preflight.get("expected_rows") or 0)
        _record(
            steps,
            "row_count",
            len(rows) == expected_rows,
            f"{len(rows)}/{expected_rows} rows",
        )
        _record(
            steps,
            "row_scores",
            all(row["score"] is not None for row in rows),
            f"{sum(1 for row in rows if row['score'] is not None)}/{len(rows)} scored",
        )
        report_path = build_report(run_id, runs_root)
        brief_path = build_brief(run_id, runs_root)
        transcripts_md = export_transcripts_markdown(run_id, runs_root)
        transcripts_html = export_transcripts_html(run_id, runs_root)
        _record(steps, "static_report", report_path.exists(), str(report_path))
        _record(steps, "brief", brief_path.exists(), str(brief_path))
        _record(steps, "transcripts_markdown", transcripts_md.exists(), str(transcripts_md))
        _record(steps, "transcripts_html", transcripts_html.exists(), str(transcripts_html))
        _record(
            steps,
            "exports",
            (store.root / "results.csv").exists() and (store.root / "results.json").exists(),
            str(store.root),
        )
    else:
        _record(steps, "row_count", False, f"{store_path} was not created")
        _record(steps, "row_scores", False, "no rows")
        _record(steps, "static_report", False, "no run")
        _record(steps, "brief", False, "no run")
        _record(steps, "transcripts_markdown", False, "no run")
        _record(steps, "transcripts_html", False, "no run")
        _record(steps, "exports", False, "no run")

    return {
        "ok": all(step["ok"] for step in steps),
        "run_id": run_id,
        "suite_path": str(suite_path),
        "runs_root": str(runs_root),
        "steps": steps,
    }


def _record(steps: list[dict[str, Any]], name: str, ok: bool, detail: str) -> None:
    steps.append({"name": name, "ok": bool(ok), "detail": detail})


def _check_guards() -> tuple[bool, str]:
    matches: list[str] = []
    for relative_path, pattern, message in GUARD_PATTERNS:
        path = ROOT / relative_path
        text = path.read_text(encoding="utf-8")
        if pattern.search(text):
            matches.append(f"{relative_path}: {message}")
    if matches:
        return False, "; ".join(matches)
    return True, "no stale provider patterns found"


def _run_pytest() -> tuple[bool, str]:
    result = subprocess.run(
        [sys.executable, "-m", "pytest"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return True, _last_output_line(result.stdout) or "passed"
    return False, _last_output_line(result.stdout + "\n" + result.stderr) or f"exit {result.returncode}"


def _last_output_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else ""
