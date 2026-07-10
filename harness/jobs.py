from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness.config import load_models, load_suite, selected_models
from harness.preflight import assert_preflight_ok
from harness.runner import make_run_id, run_suite
from harness.store import RunStore


JOBS_ROOT = Path("runs") / "_jobs"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _job_path(job_id: str, runs_root: Path = Path("runs")) -> Path:
    return runs_root / "_jobs" / f"{job_id}.json"


def _write_status(job_id: str, status: dict[str, Any], runs_root: Path = Path("runs")) -> None:
    root = runs_root / "_jobs"
    root.mkdir(parents=True, exist_ok=True)
    path = _job_path(job_id, runs_root)
    # Atomic replace so concurrent pollers never read a half-written file. On Windows the
    # replace is denied while a reader has the destination open, so retry briefly.
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(status, indent=2, default=str), encoding="utf-8")
    for attempt in range(50):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.01)
    path.write_text(json.dumps(status, indent=2, default=str), encoding="utf-8")
    tmp.unlink(missing_ok=True)


def read_job(job_id: str, runs_root: Path = Path("runs")) -> dict[str, Any] | None:
    path = _job_path(job_id, runs_root)
    for attempt in range(5):
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            time.sleep(0.02)
    return None


def list_jobs(runs_root: Path = Path("runs")) -> list[dict[str, Any]]:
    root = runs_root / "_jobs"
    if not root.exists():
        return []
    jobs = [json.loads(path.read_text(encoding="utf-8")) for path in root.glob("*.json")]
    return sorted(jobs, key=lambda job: job.get("started_at_utc", ""), reverse=True)


def expected_rows(
    suite_path: Path,
    mock: bool = False,
    model_names: list[str] | None = None,
    effort_values: list[str] | None = None,
) -> int:
    suite = load_suite(suite_path)
    models = selected_models(suite, load_models(), mock, model_names=model_names, effort_values=effort_values)
    return len(suite.tasks) * len(models) * suite.repeats


def run_progress(run_id: str, expected: int, runs_root: Path = Path("runs")) -> dict[str, Any]:
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    completed = len(rows)
    return {
        "completed": completed,
        "expected": expected,
        "fraction": completed / expected if expected else 0.0,
        "errors": sum(1 for row in rows if row.get("error")),
    }


def expected_pairwise_comparisons(run_id: str, runs_root: Path = Path("runs")) -> int:
    store = RunStore.open_existing(run_id, runs_root)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in store.rows():
        if row["track"] != "showcase" or row.get("error"):
            continue
        grouped.setdefault(f"{row['task_id']}::{row['repeat']}", []).append(row)
    return sum((len(rows) * (len(rows) - 1)) // 2 for rows in grouped.values())


def pairwise_progress(run_id: str, expected: int, runs_root: Path = Path("runs")) -> dict[str, Any]:
    from harness.pairwise import load_pairwise

    data = load_pairwise(run_id, runs_root) or {}
    comparisons = data.get("comparisons", [])
    completed = len(comparisons) if isinstance(comparisons, list) else 0
    return {
        "completed": completed,
        "expected": expected,
        "fraction": completed / expected if expected else 0.0,
        "errors": sum(1 for item in comparisons if isinstance(item, dict) and item.get("status") == "error"),
    }


def launch_run(
    suite_path: Path,
    mock: bool = False,
    force: bool = False,
    run_id: str | None = None,
    runs_root: Path = Path("runs"),
    model_names: list[str] | None = None,
    max_cost_usd: float | None = None,
    effort_values: list[str] | None = None,
    prompt_cache: bool = False,
) -> str:
    preflight = assert_preflight_ok(
        suite_path,
        mock=mock,
        model_names=model_names,
        max_cost_usd=max_cost_usd,
        effort_values=effort_values,
        prompt_cache=prompt_cache,
    )
    run_id = run_id or make_run_id()
    job_id = f"job-{run_id}"
    expected = int(preflight["expected_rows"])
    status = {
        "job_id": job_id,
        "run_id": run_id,
        "suite_path": str(suite_path),
        "mock": mock,
        "force": force,
        "model_names": model_names,
        "effort_values": effort_values or [],
        "prompt_cache": prompt_cache,
        "max_cost_usd": max_cost_usd,
        "expected_rows": expected,
        "estimated_known_cost_usd": preflight["estimated_known_cost_usd"],
        "state": "running",
        "started_at_utc": _now(),
        "finished_at_utc": None,
        "error": None,
    }
    _write_status(job_id, status, runs_root)

    def worker() -> None:
        current = dict(status)
        try:
            asyncio.run(
                run_suite(
                    suite_path,
                    mock=mock,
                    force=force,
                    run_id=run_id,
                    runs_root=runs_root,
                    model_names=model_names,
                    max_cost_usd=max_cost_usd,
                    effort_values=effort_values,
                    prompt_cache=prompt_cache,
                )
            )
            current.update({"state": "completed", "finished_at_utc": _now()})
        except Exception as exc:
            current.update(
                {
                    "state": "failed",
                    "finished_at_utc": _now(),
                    "error": str(exc),
                    "traceback": traceback.format_exc(),
                }
            )
        _write_status(job_id, current, runs_root)

    thread = threading.Thread(target=worker, name=job_id, daemon=True)
    thread.start()
    return job_id


def _launch_sidecar_job(
    job_id: str,
    status: dict[str, Any],
    work: Any,
    runs_root: Path,
) -> str:
    _write_status(job_id, status, runs_root)

    def worker() -> None:
        current = dict(status)
        try:
            work()
            current.update({"state": "completed", "finished_at_utc": _now()})
        except Exception as exc:
            current.update(
                {
                    "state": "failed",
                    "finished_at_utc": _now(),
                    "error": str(exc),
                    "traceback": traceback.format_exc(),
                }
            )
        _write_status(job_id, current, runs_root)

    thread = threading.Thread(target=worker, name=job_id, daemon=True)
    thread.start()
    return job_id


def launch_vlm_judge(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model: str | None = None,
    force: bool = False,
) -> str:
    from harness.showcase.vlm_judge import judge_screenshots_run_sync

    job_id = f"vlm-judge-{run_id}"
    status = {
        "job_id": job_id,
        "kind": "vlm_judge",
        "run_id": run_id,
        "suite_path": str(suite_path),
        "judge_model": judge_model,
        "force": force,
        "state": "running",
        "started_at_utc": _now(),
        "finished_at_utc": None,
        "error": None,
    }
    return _launch_sidecar_job(
        job_id,
        status,
        lambda: judge_screenshots_run_sync(
            run_id,
            suite_path,
            runs_root=runs_root,
            judge_model_name=judge_model,
            force=force,
        ),
        runs_root,
    )


def launch_interact(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    force: bool = False,
) -> str:
    from harness.showcase.interact import interact_run_sync

    job_id = f"interact-{run_id}"
    status = {
        "job_id": job_id,
        "kind": "interact",
        "run_id": run_id,
        "suite_path": str(suite_path),
        "force": force,
        "state": "running",
        "started_at_utc": _now(),
        "finished_at_utc": None,
        "error": None,
    }
    return _launch_sidecar_job(
        job_id,
        status,
        lambda: interact_run_sync(run_id, suite_path, runs_root=runs_root, force=force),
        runs_root,
    )


def launch_pairwise(
    run_id: str,
    suite_path: Path,
    runs_root: Path = Path("runs"),
    judge_model: str | None = None,
    judge_models: list[str] | None = None,
    force: bool = False,
) -> str:
    job_id = f"pairwise-{run_id}"
    expected = expected_pairwise_comparisons(run_id, runs_root)
    status = {
        "job_id": job_id,
        "kind": "pairwise",
        "run_id": run_id,
        "suite_path": str(suite_path),
        "judge_model": judge_model,
        "judge_models": judge_models or ([judge_model] if judge_model else []),
        "force": force,
        "expected_rows": expected,
        "state": "running",
        "started_at_utc": _now(),
        "finished_at_utc": None,
        "error": None,
    }
    _write_status(job_id, status, runs_root)

    def worker() -> None:
        from harness.pairwise import judge_showcase_run_sync

        current = dict(status)
        try:
            judge_showcase_run_sync(
                run_id,
                suite_path,
                runs_root=runs_root,
                judge_model_name=judge_model,
                judge_model_names=judge_models,
                force=force,
            )
            current.update({"state": "completed", "finished_at_utc": _now()})
        except Exception as exc:
            current.update(
                {
                    "state": "failed",
                    "finished_at_utc": _now(),
                    "error": str(exc),
                    "traceback": traceback.format_exc(),
                }
            )
        _write_status(job_id, current, runs_root)

    thread = threading.Thread(target=worker, name=job_id, daemon=True)
    thread.start()
    return job_id
