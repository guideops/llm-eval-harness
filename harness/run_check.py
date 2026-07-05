from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from harness.failures import export_failures_html, export_failures_markdown
from harness.report.brief import build_brief
from harness.report.static_html import build_report
from harness.store import RunStore
from harness.transcripts import export_transcripts_html, export_transcripts_markdown


def repair_run_exports(run_id: str, runs_root: Path = Path("runs")) -> dict[str, str]:
    store = RunStore.open_existing(run_id, runs_root)
    store.export_all()
    report = build_report(run_id, runs_root)  # also writes verdict.json/.md
    brief = build_brief(run_id, runs_root)
    transcripts_md = export_transcripts_markdown(run_id, runs_root)
    transcripts_html = export_transcripts_html(run_id, runs_root)
    failures_md = export_failures_markdown(run_id, runs_root)
    failures_html = export_failures_html(run_id, runs_root)
    return {
        "results_csv": str(store.root / "results.csv"),
        "results_json": str(store.root / "results.json"),
        "report": str(report),
        "brief": str(brief),
        "verdict": str(runs_root / run_id / "verdict.md"),
        "transcripts_md": str(transcripts_md),
        "transcripts_html": str(transcripts_html),
        "failures_md": str(failures_md),
        "failures_html": str(failures_html),
    }


def check_run(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any]:
    run_root = runs_root / run_id
    errors: list[str] = []
    warnings: list[str] = []
    metadata = _load_metadata(run_root)
    if metadata is None:
        warnings.append("run.json metadata is missing.")

    db_path = run_root / "results.sqlite"
    if not db_path.exists():
        return {
            "ok": False,
            "run_id": run_id,
            "run_root": str(run_root),
            "expected_rows": _expected_rows(metadata),
            "actual_rows": 0,
            "passed_rows": 0,
            "failed_rows": 0,
            "error_rows": 0,
            "missing_rows": None,
            "duplicate_keys": [],
            "missing_raw": [],
            "missing_artifacts": [],
            "missing_exports": _missing_exports(run_root),
            "warnings": warnings,
            "errors": [f"{db_path} is missing."],
        }

    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    expected_rows = _expected_rows(metadata)
    missing_rows = expected_rows - len(rows) if expected_rows is not None else None
    if missing_rows is not None and missing_rows != 0:
        errors.append(f"row count mismatch: {len(rows)}/{expected_rows} rows present.")

    duplicates = _duplicate_keys(rows)
    if duplicates:
        errors.append(f"duplicate task/model/repeat rows: {len(duplicates)}.")

    missing_raw = _missing_raw(rows)
    if missing_raw:
        errors.append(f"missing raw completion files: {len(missing_raw)}.")

    missing_artifacts = _missing_showcase_artifacts(rows)
    if missing_artifacts:
        errors.append(f"missing showcase artifacts: {len(missing_artifacts)}.")

    missing_exports = _missing_exports(run_root)
    if missing_exports:
        warnings.append("missing generated exports: " + ", ".join(missing_exports))

    error_rows = [row for row in rows if row.get("error")]
    return {
        "ok": not errors,
        "run_id": run_id,
        "run_root": str(run_root),
        "expected_rows": expected_rows,
        "actual_rows": len(rows),
        "passed_rows": sum(int(row.get("passed") or 0) for row in rows),
        "failed_rows": sum(1 for row in rows if not int(row.get("passed") or 0)),
        "error_rows": len(error_rows),
        "missing_rows": missing_rows,
        "duplicate_keys": duplicates,
        "missing_raw": missing_raw,
        "missing_artifacts": missing_artifacts,
        "missing_exports": missing_exports,
        "warnings": warnings,
        "errors": errors,
    }


def _load_metadata(run_root: Path) -> dict[str, Any] | None:
    path = run_root / "run.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _expected_rows(metadata: dict[str, Any] | None) -> int | None:
    if not metadata:
        return None
    suite = metadata.get("suite") or {}
    tasks = suite.get("tasks") or []
    repeats = int(suite.get("repeats") or 1)
    models = metadata.get("models") or []
    return len(tasks) * len(models) * repeats


def _duplicate_keys(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = [
        (row.get("track"), row.get("task_id"), row.get("model_name"), int(row.get("repeat") or 0))
        for row in rows
    ]
    counts = Counter(keys)
    return [
        {"track": key[0], "task_id": key[1], "model_name": key[2], "repeat": key[3], "count": count}
        for key, count in sorted(counts.items())
        if count > 1
    ]


def _missing_raw(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    missing = []
    for row in rows:
        raw_path = row.get("raw_path")
        if not raw_path or not Path(raw_path).exists():
            missing.append(_row_ref(row, raw_path))
    return missing


def _missing_showcase_artifacts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    missing = []
    for row in rows:
        if row.get("track") != "showcase" or row.get("error"):
            continue
        artifact_path = row.get("artifact_path")
        if not artifact_path or not Path(artifact_path).exists():
            missing.append(_row_ref(row, artifact_path))
    return missing


def _missing_exports(run_root: Path) -> list[str]:
    names = [
        "results.csv",
        "results.json",
        "report.html",
        "brief.md",
        "transcripts.md",
        "transcripts.html",
        "failures.md",
        "failures.html",
    ]
    return [name for name in names if not (run_root / name).exists()]


def _row_ref(row: dict[str, Any], path: str | None) -> dict[str, Any]:
    return {
        "row_id": row.get("row_id", ""),
        "track": row.get("track", ""),
        "task_id": row.get("task_id", ""),
        "model_name": row.get("model_name", ""),
        "repeat": int(row.get("repeat") or 0),
        "path": path or "",
    }
