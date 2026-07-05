from __future__ import annotations

from pathlib import Path

import streamlit as st

from app.common import (
    cached_analytics,
    cached_human_labels,
    cached_pairwise,
    cached_reference,
    cached_run_check,
    cached_review_summary,
    format_cost,
    merge_review_upload,
    page,
    prepare_brief,
    prepare_bundle,
    prepare_reference,
    prepare_report,
    prepare_review,
    repair_outputs,
    run_files,
    selected_run,
)
from harness.config import load_models
from harness.jobs import expected_pairwise_comparisons, launch_pairwise, pairwise_progress, read_job


page("Home")

st.title("LLM Eval Harness")
st.caption("Run small model comparisons, inspect raw behavior, and package video-ready artifacts.")

run_id = selected_run()
if not run_id:
    st.stop()

data = cached_analytics(run_id)
summary = data["summary"]
metadata = data["metadata"] or {}

cols = st.columns(5)
cols[0].metric("Rows", summary["rows"])
cols[1].metric("Models", summary["models"])
cols[2].metric("Tasks", summary["tasks"])
cols[3].metric("Avg score", f"{summary['avg_score']:.2f}")
cols[4].metric("Cost", format_cost(summary["total_cost"]))

failures = data.get("failures", [])
if failures:
    st.warning(f"{len(failures)} failure or low-score rows are available in the Failure Gallery.")

st.subheader("Run Outputs")
suite_path = metadata.get("suite_path")
pairwise_expected = expected_pairwise_comparisons(run_id)
health = cached_run_check(run_id)
health_cols = st.columns(5)
health_cols[0].metric("Run health", "ok" if health["ok"] else "needs repair")
expected = health["expected_rows"] if health["expected_rows"] is not None else "unknown"
health_cols[1].metric("Rows checked", f"{health['actual_rows']}/{expected}")
health_cols[2].metric("Row errors", health["error_rows"])
health_cols[3].metric("Missing exports", len(health["missing_exports"]))
health_cols[4].metric("Missing raw", len(health["missing_raw"]))
if health["warnings"]:
    with st.expander("Run health warnings", expanded=not health["ok"]):
        for warning in health["warnings"]:
            st.warning(warning)
if health["errors"]:
    with st.expander("Run health errors", expanded=True):
        for error in health["errors"]:
            st.error(error)

actions = st.columns(6)
if actions[0].button("Generate report", type="primary", width="stretch"):
    path = prepare_report(run_id)
    st.success(f"Wrote {path}")
if actions[1].button("Generate brief", width="stretch"):
    path = prepare_brief(run_id)
    st.success(f"Wrote {path}")
if actions[2].button("Create bundle", width="stretch"):
    path = prepare_bundle(run_id)
    st.success(f"Wrote {path}")
if actions[3].button("Export review sheet", width="stretch"):
    path = prepare_review(run_id)
    st.success(f"Wrote {path}")
if actions[4].button("Fetch AA reference", width="stretch"):
    path = prepare_reference(run_id)
    if path is None:
        st.error("ARTIFICIAL_ANALYSIS_API_KEY is not configured.")
    else:
        st.success(f"Wrote {path}")
judge_options = [model.name for model in load_models() if model.enabled]
default_judge = metadata.get("judge_model") or "claude-opus-4-8-native"
default_judges = [default_judge] if default_judge in judge_options else judge_options[:1]
selected_judges = st.multiselect("Judge models", judge_options, default=default_judges)
if actions[5].button(
    "Judge showcase",
    width="stretch",
    disabled=not suite_path or pairwise_expected == 0,
):
    job_id = launch_pairwise(run_id, Path(suite_path), judge_models=selected_judges or None)
    st.session_state["last_pairwise_job_id"] = job_id
    st.success(f"Launched {job_id}")

repair_cols = st.columns([1, 5])
if repair_cols[0].button("Repair outputs", width="stretch"):
    repaired = repair_outputs(run_id)
    st.success("Regenerated " + ", ".join(repaired))
repair_cols[1].caption("Repair regenerates derived CSV/JSON/report/brief/transcript files; it does not re-run model calls.")

pairwise_job_id = st.session_state.get("last_pairwise_job_id")
if pairwise_job_id:
    job = read_job(pairwise_job_id)
    if job and job.get("run_id") == run_id:
        progress = pairwise_progress(run_id, int(job.get("expected_rows") or pairwise_expected))
        st.progress(min(progress["fraction"], 1.0))
        job_cols = st.columns(4)
        job_cols[0].metric("Pairwise job", job["state"])
        job_cols[1].metric("Comparisons", f"{progress['completed']}/{progress['expected']}")
        job_cols[2].metric("Errors", progress["errors"])
        job_cols[3].metric("Job", job["job_id"])
        if job.get("error"):
            st.error(job["error"])
        if job["state"] == "running":
            st.caption("Refresh the page to update pairwise progress.")
        else:
            cached_pairwise.clear()

files = run_files(run_id)
download_rows = [
    [
        ("Report HTML", files["report"], "text/html"),
        ("Brief MD", files["brief"], "text/markdown"),
        ("Results CSV", files["csv"], "text/csv"),
        ("Results JSON", files["json"], "application/json"),
        ("Bundle ZIP", files["bundle"], "application/zip"),
    ],
    [
        ("Review CSV", files["review"], "text/csv"),
        ("Review HTML", files["review_html"], "text/html"),
        ("Transcripts MD", files["transcripts_md"], "text/markdown"),
        ("Transcripts HTML", files["transcripts_html"], "text/html"),
    ],
    [
        ("Pairwise CSV", files["pairwise_csv"], "text/csv"),
        ("Pairwise JSON", files["pairwise_json"], "application/json"),
        ("Failures MD", files["failures_md"], "text/markdown"),
        ("Failures HTML", files["failures_html"], "text/html"),
        ("AA CSV", files["reference_csv"], "text/csv"),
        ("AA JSON", files["reference_json"], "application/json"),
    ],
]
for downloads in download_rows:
    download_cols = st.columns(len(downloads))
    for col, (label, path, mime) in zip(download_cols, downloads):
        if path.exists():
            col.download_button(
                label,
                data=path.read_bytes(),
                file_name=path.name,
                mime=mime,
                width="stretch",
            )
        else:
            col.button(label, disabled=True, width="stretch")

pairwise = cached_pairwise(run_id)
if pairwise:
    pairwise_cols = st.columns(3)
    pairwise_cols[0].metric("Pairwise comparisons", len(pairwise.get("comparisons", [])))
    pairwise_cols[1].metric("Judge", pairwise.get("judge_model", ""))
    pairwise_cols[2].metric("Updated", str(pairwise.get("updated_at_utc", ""))[:19])

reference = cached_reference(run_id)
if reference:
    reference_cols = st.columns(3)
    reference_cols[0].metric("AA models", reference.get("count", 0))
    reference_cols[1].metric("AA page", reference.get("page", ""))
    reference_cols[2].metric("AA fetched", str(reference.get("fetched_at_utc", ""))[:19])

review = cached_review_summary(run_id)
if review["total_labels"]:
    review_cols = st.columns(4)
    review_cols[0].metric("Human labels", review["total_labels"])
    review_cols[1].metric("Human scores", review["scored_rows"])
    review_cols[2].metric("Human picks", review["picked_rows"])
    review_cols[3].metric("Notes", review["noted_rows"])
    if review["models"]:
        st.dataframe(review["models"], width="stretch", hide_index=True)

with st.expander("Merge human review labels"):
    st.caption("Upload a filled review.csv. Editable columns are human_score, human_pick, and notes.")
    upload = st.file_uploader("Review CSV", type=["csv"], label_visibility="collapsed")
    if upload is not None and st.button("Merge review labels"):
        path = merge_review_upload(run_id, upload.getvalue().decode("utf-8"))
        cached_human_labels.clear()
        st.success(f"Wrote {path}")

suite = metadata.get("suite", {})
if suite:
    st.subheader("Run Context")
    st.write(
        {
            "suite": suite.get("name"),
            "repeats": suite.get("repeats"),
            "concurrency": suite.get("concurrency"),
            "mock": metadata.get("mock"),
            "created_at_utc": metadata.get("created_at_utc"),
        }
    )

st.subheader("Leaderboard")
st.dataframe(data["models"], width="stretch", hide_index=True)

st.subheader("Tracks")
st.dataframe(data["tracks"], width="stretch", hide_index=True)
