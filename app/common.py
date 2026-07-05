from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from harness.pairwise import load_pairwise
from harness.bundle import prepare_bundle as prepare_run_bundle
from harness.report.brief import build_brief
from harness.report.dashboard import build_report
from harness.report.delta_brief import build_delta_brief
from harness.report.analytics import compare_runs, list_runs, run_analytics, write_run_comparison
from harness.report.reference import fetch_and_write_reference, load_reference
from harness.report.theme import streamlit_css
from harness.review import export_review_csv, load_human_labels, merge_review_csv_text, review_summary
from harness.run_check import check_run, repair_run_exports
from harness.verdict import build_verdict
from harness.longitudinal import (
    list_indexed_suites,
    load_baselines,
    pin_baseline,
    regression_check,
    timeline,
)


def page(title: str) -> None:
    st.set_page_config(page_title=f"{title} · LLM Eval Harness", layout="wide")
    st.markdown(streamlit_css(), unsafe_allow_html=True)


@st.cache_data(ttl=2)
def cached_runs() -> list[str]:
    return list_runs()


@st.cache_data(ttl=2)
def cached_analytics(run_id: str) -> dict[str, Any]:
    return run_analytics(run_id)


@st.cache_data(ttl=2)
def cached_run_comparison(base_run_id: str, candidate_run_id: str) -> dict[str, Any]:
    return compare_runs(base_run_id, candidate_run_id)


def prepare_run_comparison(base_run_id: str, candidate_run_id: str) -> dict[str, Path]:
    return write_run_comparison(base_run_id, candidate_run_id)


def prepare_delta_brief(base_run_id: str, candidate_run_id: str) -> Path:
    return build_delta_brief(base_run_id, candidate_run_id)


def selected_run() -> str | None:
    runs = cached_runs()
    if not runs:
        st.info("No runs yet. Launch one from New Run or use the CLI.")
        return None
    query_run = st.query_params.get("run")
    index = runs.index(query_run) if query_run in runs else 0
    run_id = st.selectbox("Run", runs, index=index)
    if run_id:
        st.query_params["run"] = run_id
    return run_id


def format_cost(value: float | None) -> str:
    return "$0.000000" if not value else f"${value:.6f}"


def artifact_path(path: str | None) -> Path | None:
    if not path:
        return None
    candidate = Path(path)
    return candidate if candidate.exists() else None


def run_root(run_id: str) -> Path:
    return Path("runs") / run_id


def run_files(run_id: str) -> dict[str, Path]:
    root = run_root(run_id)
    return {
        "report": root / "report.html",
        "brief": root / "brief.md",
        "verdict": root / "verdict.md",
        "csv": root / "results.csv",
        "json": root / "results.json",
        "pairwise_json": root / "pairwise.json",
        "pairwise_csv": root / "pairwise.csv",
        "reference_json": root / "reference" / "artificial_analysis.json",
        "reference_csv": root / "reference" / "artificial_analysis.csv",
        "review": root / "review.csv",
        "review_html": root / "review.html",
        "transcripts_md": root / "transcripts.md",
        "transcripts_html": root / "transcripts.html",
        "failures_md": root / "failures.md",
        "failures_html": root / "failures.html",
        "bundle": Path("runs") / f"{run_id}.zip",
    }


def prepare_report(run_id: str) -> Path:
    path = build_report(run_id)
    cached_analytics.clear()
    cached_run_check.clear()
    return path


def prepare_brief(run_id: str) -> Path:
    path = build_brief(run_id)
    cached_run_check.clear()
    return path


def prepare_review(run_id: str) -> Path:
    path = export_review_csv(run_id)
    cached_analytics.clear()
    cached_run_check.clear()
    return path


def prepare_bundle(run_id: str) -> Path:
    path = prepare_run_bundle(run_id)["bundle"]
    cached_analytics.clear()
    cached_run_check.clear()
    return path


def prepare_reference(run_id: str) -> Path | None:
    path = fetch_and_write_reference(run_id)
    cached_reference.clear()
    return path


def repair_outputs(run_id: str) -> dict[str, str]:
    repaired = repair_run_exports(run_id)
    cached_run_check.clear()
    cached_analytics.clear()
    return repaired


def merge_review_upload(run_id: str, csv_text: str) -> Path:
    path = merge_review_csv_text(run_id, csv_text)
    cached_analytics.clear()
    return path


@st.cache_data(ttl=2)
def cached_human_labels(run_id: str) -> dict[str, dict[str, Any]]:
    return load_human_labels(run_id)


@st.cache_data(ttl=2)
def cached_review_summary(run_id: str) -> dict[str, Any]:
    return review_summary(run_id)


@st.cache_data(ttl=2)
def cached_pairwise(run_id: str) -> dict[str, Any] | None:
    return load_pairwise(run_id)


@st.cache_data(ttl=2)
def cached_reference(run_id: str) -> dict[str, Any] | None:
    return load_reference(run_id)


@st.cache_data(ttl=2)
def cached_run_check(run_id: str) -> dict[str, Any]:
    return check_run(run_id)


@st.cache_data(ttl=2)
def cached_verdict(run_id: str) -> dict[str, Any]:
    return build_verdict(run_id)


@st.cache_data(ttl=2)
def cached_indexed_suites() -> list[str]:
    return list_indexed_suites()


@st.cache_data(ttl=2)
def cached_timeline(suite: str) -> dict[str, Any]:
    return timeline(suite)


@st.cache_data(ttl=2)
def cached_regression(suite: str) -> dict[str, Any]:
    return regression_check(suite)


@st.cache_data(ttl=2)
def cached_baselines() -> dict[str, str]:
    return load_baselines()


def set_baseline(suite: str, run_id: str) -> None:
    pin_baseline(suite, run_id)
    cached_baselines.clear()
    cached_regression.clear()


@st.cache_data(ttl=2)
def cached_raw_score_details(raw_path: str | None) -> dict[str, Any]:
    if not raw_path:
        return {}
    path = Path(raw_path)
    if not path.exists():
        return {}
    try:
        import json

        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    details = raw.get("raw", {}).get("score_details", {})
    return details if isinstance(details, dict) else {}
