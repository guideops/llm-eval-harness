from __future__ import annotations

import asyncio
import csv
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness.config import load_suite
from harness.store import RunStore


DEFAULT_STEP_TIMEOUT_MS = 5000

VALID_ACTIONS = {
    "click": ("selector",),
    "fill": ("selector", "text"),
    "press": ("key",),
    "wait": ("ms",),
    "expect_selector": ("selector",),
    "expect_text": ("text",),
    "expect_not_text": ("text",),
}


def interactions_json_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "interactions.json"


def interactions_csv_path(run_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / run_id / "interactions.csv"


def load_interactions(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = interactions_json_path(run_id, runs_root)
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_steps(steps: list[dict[str, Any]], task_id: str = "") -> list[dict[str, Any]]:
    normalized = []
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError(f"{task_id}: interaction step {index} must be a mapping")
        action = str(step.get("action", "")).strip().lower()
        if action not in VALID_ACTIONS:
            raise ValueError(f"{task_id}: unknown interaction action '{action}' at step {index}")
        for field in VALID_ACTIONS[action]:
            if step.get(field) in (None, ""):
                raise ValueError(f"{task_id}: interaction step {index} ({action}) requires '{field}'")
        normalized.append({**step, "action": action})
    return normalized


async def execute_steps(page: Any, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Run steps against a Playwright-like page; a failed step is recorded and execution continues."""
    results = []
    for index, step in enumerate(steps):
        action = step["action"]
        timeout = int(step.get("timeout_ms") or DEFAULT_STEP_TIMEOUT_MS)
        ok = True
        error = None
        try:
            if action == "click":
                await page.click(step["selector"], timeout=timeout)
            elif action == "fill":
                await page.fill(step["selector"], str(step["text"]), timeout=timeout)
            elif action == "press":
                if step.get("selector"):
                    await page.press(step["selector"], str(step["key"]), timeout=timeout)
                else:
                    await page.keyboard.press(str(step["key"]))
            elif action == "wait":
                await page.wait_for_timeout(int(step["ms"]))
            elif action == "expect_selector":
                await page.wait_for_selector(step["selector"], timeout=timeout)
            elif action == "expect_text":
                body = await page.inner_text("body")
                if str(step["text"]) not in body:
                    ok = False
                    error = f"text not found: {step['text']!r}"
            elif action == "expect_not_text":
                body = await page.inner_text("body")
                if str(step["text"]) in body:
                    ok = False
                    error = f"unexpected text present: {step['text']!r}"
        except Exception as exc:
            ok = False
            error = str(exc)
        results.append({"index": index, "action": action, "ok": ok, "error": error})
    return results


def score_interaction(
    step_results: list[dict[str, Any]],
    page_errors: list[str],
    console_errors: list[str],
) -> dict[str, Any]:
    # every step is a check, plus one implicit "no uncaught page errors" check
    checks = len(step_results) + 1
    passed = sum(1 for item in step_results if item["ok"]) + (0 if page_errors else 1)
    return {
        "checks": checks,
        "passed_checks": passed,
        "score": passed / checks if checks else 0.0,
        "passed": passed == checks,
        "page_errors": page_errors,
        "console_errors": console_errors,
    }


async def interact_run(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    force: bool = False,
    width: int = 1280,
    height: int = 720,
) -> Path:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Install render support with `uv sync --extra render`.") from exc

    suite = load_suite(suite_path)
    store = RunStore.open_existing(run_id, runs_root)
    task_by_id = {task.id: task for task in suite.tasks if task.interactions}
    existing = load_interactions(run_id, runs_root) or {}
    existing_by_row = {
        item["row_id"]: item
        for item in existing.get("results", [])
        if isinstance(item, dict) and item.get("row_id")
    }

    targets = [
        row
        for row in store.rows()
        if row["track"] == "showcase"
        and not row.get("error")
        and row.get("artifact_path")
        and row["task_id"] in task_by_id
    ]

    results: list[dict[str, Any]] = []
    pending = [row for row in targets if force or row["row_id"] not in existing_by_row]
    results.extend(existing_by_row[row["row_id"]] for row in targets if not force and row["row_id"] in existing_by_row)

    if pending:
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            try:
                for row in pending:
                    task = task_by_id[row["task_id"]]
                    steps = normalize_steps(task.interactions, task.id)
                    results.append(await _interact_one(browser, row, steps, width, height))
            finally:
                await browser.close()

    output = {
        "run_id": run_id,
        "suite": suite.name,
        "updated_at_utc": datetime.now(UTC).isoformat(),
        "results": sorted(results, key=lambda item: item["row_id"]),
        "leaderboard": interaction_leaderboard(results),
    }
    path = interactions_json_path(run_id, runs_root)
    path.write_text(json.dumps(output, indent=2, default=str), encoding="utf-8")
    export_interactions_csv(run_id, runs_root, output)
    return path


async def _interact_one(
    browser: Any,
    row: dict[str, Any],
    steps: list[dict[str, Any]],
    width: int,
    height: int,
) -> dict[str, Any]:
    base = {
        "row_id": row["row_id"],
        "task_id": row["task_id"],
        "model_name": row["model_name"],
        "repeat": int(row["repeat"]),
    }
    page_errors: list[str] = []
    console_errors: list[str] = []
    page = await browser.new_page(viewport={"width": width, "height": height})
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    try:
        await page.goto(Path(row["artifact_path"]).resolve().as_uri(), wait_until="load")
        step_results = await execute_steps(page, steps)
    except Exception as exc:
        return {**base, "score": 0.0, "passed": False, "error": f"artifact load failed: {exc}", "steps": []}
    finally:
        await page.close()
    scored = score_interaction(step_results, page_errors, console_errors)
    return {**base, **scored, "steps": step_results, "error": None}


def interaction_leaderboard(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    stats: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"model_name": "", "rows": 0, "passed_rows": 0, "score_sum": 0.0, "errors": 0}
    )
    for item in results:
        entry = stats[item["model_name"]]
        entry["model_name"] = item["model_name"]
        if item.get("error"):
            entry["errors"] += 1
        entry["rows"] += 1
        entry["score_sum"] += float(item.get("score") or 0.0)
        if item.get("passed"):
            entry["passed_rows"] += 1
    out = []
    for entry in stats.values():
        rows = entry["rows"]
        out.append(
            {
                "model_name": entry["model_name"],
                "rows": rows,
                "passed_rows": entry["passed_rows"],
                "errors": entry["errors"],
                "avg_interaction_score": entry["score_sum"] / rows if rows else 0.0,
            }
        )
    return sorted(out, key=lambda item: item["avg_interaction_score"], reverse=True)


def export_interactions_csv(
    run_id: str,
    runs_root: Path = Path("runs"),
    data: dict[str, Any] | None = None,
) -> Path:
    data = data or load_interactions(run_id, runs_root) or {"results": []}
    path = interactions_csv_path(run_id, runs_root)
    fields = ["row_id", "task_id", "model_name", "repeat", "score", "passed", "checks", "passed_checks", "error"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for item in data.get("results", []):
            writer.writerow({field: item.get(field, "") for field in fields})
    return path


def interact_run_sync(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    force: bool = False,
    width: int = 1280,
    height: int = 720,
) -> Path:
    return asyncio.run(
        interact_run(run_id, suite_path, runs_root, force=force, width=width, height=height)
    )
