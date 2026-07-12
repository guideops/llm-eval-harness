"""FastAPI backend for the React UI.

Thin HTTP wrappers over the UI-agnostic core in `harness/` — no provider,
scoring, or store logic lives here (same rule as `app/` and `cli.py`).

Run: `uv run uvicorn api.main:app --port 8000 --reload`
The Vite dev server (:5173) proxies `/api` here; a production build of
`web/dist` is served statically when present.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from harness.config import VALID_EFFORTS, load_models, load_suite, model_rows
from harness.jobs import (
    launch_interact,
    launch_pairwise,
    launch_run,
    launch_vlm_judge,
    list_jobs,
    read_job,
    run_progress,
)
from harness.longitudinal import (
    list_indexed_suites,
    load_baselines,
    pin_baseline,
    regression_check,
    timeline,
)
from harness.pairwise import load_pairwise
from harness.picks import add_pick, load_picks
from harness.showcase.interact import load_interactions
from harness.showcase.vlm_judge import load_vlm_judge
from harness.preflight import preflight_suite
from harness.report.analytics import (
    compare_runs,
    list_runs,
    load_run_metadata,
    run_analytics,
)
from harness.report.reference import load_reference
from harness.review import review_summary
from harness.verdict import build_verdict

RUNS_ROOT = Path("runs")
SUITES_ROOT = Path("suites")
WEB_DIST = Path("web") / "dist"

app = FastAPI(title="LLM Eval Harness API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _run_root(run_id: str) -> Path:
    root = (RUNS_ROOT / run_id).resolve()
    if not root.is_relative_to(RUNS_ROOT.resolve()) or not root.is_dir():
        raise HTTPException(status_code=404, detail=f"run {run_id} not found")
    return root


def _strip_heavy(row: dict[str, Any]) -> dict[str, Any]:
    slim = dict(row)
    text = slim.get("text") or ""
    slim["text_preview"] = " ".join(text.split())[:240]
    slim.pop("text", None)
    return slim


@app.get("/api/runs")
def api_runs() -> list[dict[str, Any]]:
    out = []
    for run_id in list_runs(RUNS_ROOT):
        metadata = load_run_metadata(run_id, RUNS_ROOT) or {}
        suite = metadata.get("suite")
        models = metadata.get("requested_models") or metadata.get("models") or []
        model_names = [m.get("name") if isinstance(m, dict) else str(m) for m in models]
        out.append(
            {
                "run_id": run_id,
                "suite": suite.get("name") if isinstance(suite, dict) else suite,
                "created_at_utc": metadata.get("created_at_utc"),
                "mock": bool(metadata.get("mock")),
                "models": model_names,
            }
        )
    return out


@app.get("/api/runs/{run_id}/analytics")
def api_analytics(run_id: str) -> dict[str, Any]:
    _run_root(run_id)
    data = run_analytics(run_id, RUNS_ROOT)
    data["rows"] = [_strip_heavy(row) for row in data["rows"]]
    return data


@app.get("/api/runs/{run_id}/rows/{row_id}")
def api_row(run_id: str, row_id: str) -> dict[str, Any]:
    _run_root(run_id)
    data = run_analytics(run_id, RUNS_ROOT)
    for row in data["rows"]:
        if row["row_id"] == row_id:
            raw_path = row.get("raw_path")
            details: dict[str, Any] = {}
            if raw_path and Path(raw_path).exists():
                try:
                    raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
                    details = raw.get("raw", {}).get("score_details", {}) or {}
                except Exception:
                    details = {}
            return {**row, "score_details": details}
    raise HTTPException(status_code=404, detail=f"row {row_id} not found")


@app.get("/api/runs/{run_id}/verdict")
def api_verdict(run_id: str) -> dict[str, Any]:
    _run_root(run_id)
    return build_verdict(run_id, RUNS_ROOT)


@app.get("/api/runs/{run_id}/pairwise")
def api_pairwise(run_id: str) -> dict[str, Any] | None:
    _run_root(run_id)
    return load_pairwise(run_id, RUNS_ROOT)


@app.get("/api/runs/{run_id}/vlm-judge")
def api_vlm_judge(run_id: str) -> dict[str, Any] | None:
    _run_root(run_id)
    return load_vlm_judge(run_id, RUNS_ROOT)


@app.get("/api/runs/{run_id}/interactions")
def api_interactions(run_id: str) -> dict[str, Any] | None:
    _run_root(run_id)
    return load_interactions(run_id, RUNS_ROOT)


class SidecarJobRequest(BaseModel):
    suite_path: str
    judge_model: str | None = None
    force: bool = False


def _suite_path_or_404(suite_path: str) -> Path:
    path = Path(suite_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"suite {suite_path} not found")
    return path


@app.post("/api/runs/{run_id}/vlm-judge")
def api_launch_vlm_judge(run_id: str, request: SidecarJobRequest) -> dict[str, Any]:
    _run_root(run_id)
    path = _suite_path_or_404(request.suite_path)
    job_id = launch_vlm_judge(
        run_id,
        path,
        runs_root=RUNS_ROOT,
        judge_model=request.judge_model,
        force=request.force,
    )
    return {"job_id": job_id}


@app.post("/api/runs/{run_id}/pairwise")
def api_launch_pairwise(run_id: str, request: SidecarJobRequest) -> dict[str, Any]:
    _run_root(run_id)
    path = _suite_path_or_404(request.suite_path)
    job_id = launch_pairwise(
        run_id,
        path,
        runs_root=RUNS_ROOT,
        judge_model=request.judge_model,
        force=request.force,
    )
    return {"job_id": job_id}


class PickRef(BaseModel):
    run_id: str
    row_id: str
    model_name: str


class PickRequest(BaseModel):
    task_id: str
    winner: PickRef
    contenders: list[PickRef]


@app.get("/api/picks")
def api_picks() -> dict[str, Any]:
    return load_picks(RUNS_ROOT)


@app.post("/api/picks")
def api_add_pick(request: PickRequest) -> dict[str, Any]:
    return add_pick(
        request.task_id,
        request.winner.model_dump(),
        [ref.model_dump() for ref in request.contenders],
        runs_root=RUNS_ROOT,
    )


@app.post("/api/runs/{run_id}/interactions")
def api_launch_interact(run_id: str, request: SidecarJobRequest) -> dict[str, Any]:
    _run_root(run_id)
    path = _suite_path_or_404(request.suite_path)
    job_id = launch_interact(run_id, path, runs_root=RUNS_ROOT, force=request.force)
    return {"job_id": job_id}


@app.get("/api/runs/{run_id}/reference")
def api_reference(run_id: str) -> dict[str, Any] | None:
    _run_root(run_id)
    return load_reference(run_id, RUNS_ROOT)


@app.get("/api/runs/{run_id}/review")
def api_review(run_id: str) -> dict[str, Any]:
    _run_root(run_id)
    return review_summary(run_id, RUNS_ROOT)


@app.get("/api/runs/{run_id}/files/{file_path:path}")
def api_run_file(run_id: str, file_path: str) -> FileResponse:
    root = _run_root(run_id)
    target = (root / file_path).resolve()
    if not target.is_relative_to(root) or not target.is_file():
        raise HTTPException(status_code=404, detail="file not found")
    return FileResponse(target)


@app.get("/api/compare")
def api_compare(base: str, candidate: str) -> dict[str, Any]:
    _run_root(base)
    _run_root(candidate)
    return compare_runs(base, candidate, RUNS_ROOT)


@app.get("/api/suites")
def api_suites() -> list[dict[str, Any]]:
    out = []
    for path in sorted(SUITES_ROOT.glob("*.yaml")):
        try:
            suite = load_suite(path)
            out.append(
                {
                    "path": str(path).replace("\\", "/"),
                    "name": suite.name,
                    "tasks": len(suite.tasks),
                    "repeats": suite.repeats,
                    "tracks": sorted({task.track for task in suite.tasks}),
                    "models": suite.models,
                }
            )
        except Exception as exc:
            out.append({"path": str(path).replace("\\", "/"), "name": path.stem, "error": str(exc)})
    return out


@app.get("/api/models")
def api_models(include_disabled: bool = False) -> list[dict[str, Any]]:
    return model_rows(load_models(), include_disabled=include_disabled)


@app.get("/api/efforts")
def api_efforts() -> list[str]:
    return list(VALID_EFFORTS)


class PreflightRequest(BaseModel):
    suite_path: str
    mock: bool = True
    model_names: list[str] | None = None
    max_cost_usd: float | None = None
    effort_values: list[str] | None = None
    prompt_cache: bool = False


@app.post("/api/preflight")
def api_preflight(request: PreflightRequest) -> dict[str, Any]:
    path = Path(request.suite_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"suite {request.suite_path} not found")
    return preflight_suite(
        path,
        mock=request.mock,
        model_names=request.model_names or None,
        max_cost_usd=request.max_cost_usd,
        effort_values=request.effort_values or None,
        prompt_cache=request.prompt_cache,
    )


class LaunchRequest(PreflightRequest):
    force: bool = False


@app.post("/api/jobs")
def api_launch(request: LaunchRequest) -> dict[str, Any]:
    path = Path(request.suite_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"suite {request.suite_path} not found")
    try:
        job_id = launch_run(
            path,
            mock=request.mock,
            force=request.force,
            runs_root=RUNS_ROOT,
            model_names=request.model_names or None,
            max_cost_usd=request.max_cost_usd,
            effort_values=request.effort_values or None,
            prompt_cache=request.prompt_cache,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"job_id": job_id}


@app.get("/api/jobs")
def api_jobs() -> list[dict[str, Any]]:
    return list_jobs(RUNS_ROOT)


@app.get("/api/jobs/{job_id}")
def api_job(job_id: str) -> dict[str, Any]:
    job = read_job(job_id, RUNS_ROOT)
    if job is None:
        raise HTTPException(status_code=404, detail=f"job {job_id} not found")
    expected = int(job.get("expected_rows") or 0)
    run_id = job.get("run_id")
    progress = None
    if run_id and (RUNS_ROOT / run_id / "results.sqlite").exists():
        progress = run_progress(run_id, expected, RUNS_ROOT)
    return {**job, "progress": progress}


@app.get("/api/timeline/suites")
def api_timeline_suites(include_mock: bool = False) -> list[str]:
    return list_indexed_suites(RUNS_ROOT, include_mock=include_mock)


@app.get("/api/timeline/{suite}")
def api_timeline(suite: str, include_mock: bool = False) -> dict[str, Any]:
    return timeline(suite, RUNS_ROOT, include_mock=include_mock)


@app.get("/api/regression/{suite}")
def api_regression(suite: str, include_mock: bool = False) -> dict[str, Any]:
    return regression_check(suite, RUNS_ROOT, include_mock=include_mock)


@app.get("/api/baselines")
def api_baselines() -> dict[str, str]:
    return load_baselines(RUNS_ROOT)


class BaselineRequest(BaseModel):
    suite: str
    run_id: str


@app.post("/api/baselines")
def api_pin_baseline(request: BaselineRequest) -> dict[str, str]:
    pin_baseline(request.suite, request.run_id, RUNS_ROOT)
    return load_baselines(RUNS_ROOT)


class SpaStaticFiles(StaticFiles):
    """StaticFiles with an index.html fallback so client-route deep links survive refresh."""

    async def get_response(self, path: str, scope: Any):  # type: ignore[override]
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404:
                return await super().get_response("index.html", scope)
            raise
        if response.status_code == 404:
            return await super().get_response("index.html", scope)
        return response


# Serve the production React build when it exists (single-process deploy).
if WEB_DIST.is_dir():
    app.mount("/", SpaStaticFiles(directory=WEB_DIST, html=True), name="web")
