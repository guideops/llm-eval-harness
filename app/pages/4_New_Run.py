from __future__ import annotations

from pathlib import Path

import streamlit as st

from app.common import page
from harness.config import VALID_EFFORTS, load_models, load_suite
from harness.jobs import launch_run, list_jobs, pairwise_progress, read_job, run_progress
from harness.preflight import preflight_suite
from harness.providers.ollama import ollama_status_sync


page("New Run")

st.title("New Run")
st.caption("Runs are launched in a background worker and written to SQLite; this page only polls progress.")

suites = sorted(Path("suites").glob("*.yaml"))
if not suites:
    st.error("No suite YAML files found.")
    st.stop()

with st.form("launch-run"):
    suite = st.selectbox("Suite", suites, format_func=lambda path: path.name)
    suite_config = load_suite(suite)
    all_models = load_models()
    show_disabled = st.checkbox("Show disabled/template models", value=False)
    visible_models = all_models if show_disabled else [model for model in all_models if model.enabled]
    model_options = [model.name for model in visible_models]
    suite_defaults = suite_config.models or [model.name for model in all_models if model.enabled]
    default_models = [name for name in suite_defaults if name in model_options]
    selected_models = st.multiselect("Models", model_options, default=default_models)
    effort_values = st.multiselect("Anthropic effort sweep", list(VALID_EFFORTS), default=[])
    prompt_cache = st.checkbox("Anthropic prompt cache", value=False)
    mock = st.checkbox("Mock provider", value=True)
    force = st.checkbox("Force re-run cached rows", value=False)
    max_cost = st.number_input("Max known cost USD", min_value=0.0, value=0.0, step=0.1)
    run_id = st.text_input("Run id", value="")
    submitted = st.form_submit_button("Launch")

max_cost_usd = max_cost if max_cost > 0 else None
preflight = preflight_suite(
    suite,
    mock=mock,
    model_names=selected_models,
    max_cost_usd=max_cost_usd,
    effort_values=effort_values or None,
    prompt_cache=prompt_cache,
)
st.subheader("Preflight")
cols = st.columns(6)
cols[0].metric("Ready", "yes" if preflight["ok"] else "no")
cols[1].metric("Rows", preflight["expected_rows"])
cols[2].metric("Tasks", preflight["tasks"])
cols[3].metric("Models", len(preflight["selected_models"]))
cols[4].metric("Known cost", f"${float(preflight['estimated_known_cost_usd']):.6f}")
cols[5].metric("Max context", f"{int(preflight['max_estimated_context_tokens']):,}")
if preflight["selected_models"]:
    st.caption("Models: " + ", ".join(preflight["selected_models"]))
if preflight["max_cost_usd"] is not None:
    st.caption(f"Cost cap: ${float(preflight['max_cost_usd']):.6f}")
for warning in preflight["warnings"]:
    st.warning(warning)
for error in preflight["errors"]:
    st.error(error)

if submitted:
    if not selected_models:
        st.error("Select at least one model.")
    elif not preflight["ok"]:
        st.error("Fix preflight errors before launching.")
    else:
        job_id = launch_run(
            suite,
            mock=mock,
            force=force,
            run_id=run_id.strip() or None,
            model_names=selected_models,
            max_cost_usd=max_cost_usd,
            effort_values=effort_values or None,
            prompt_cache=prompt_cache,
        )
        st.session_state["last_job_id"] = job_id
        st.success(f"Launched {job_id}")

with st.expander("Local Ollama"):
    status = ollama_status_sync()
    cols = st.columns(3)
    cols[0].metric("Available", "yes" if status["available"] else "no")
    cols[1].metric("Base URL", status["base_url"])
    cols[2].metric("Models", len(status.get("models", [])))
    if status.get("error"):
        st.warning(status["error"])
    elif status.get("models"):
        st.dataframe(status["models"], width="stretch", hide_index=True)
    st.caption("Use a disabled Ollama template model by enabling disabled/template models above, or add your installed model id to harness/models.yaml.")

jobs = list_jobs()
if jobs:
    st.subheader("Jobs")
    st.dataframe(jobs, width="stretch", hide_index=True)

job_id = st.session_state.get("last_job_id") or (jobs[0]["job_id"] if jobs else None)
if job_id:
    job = read_job(job_id)
    if job:
        if job.get("kind") == "pairwise":
            progress = pairwise_progress(job["run_id"], int(job["expected_rows"]))
            row_label = "Comparisons"
        else:
            progress = run_progress(job["run_id"], int(job["expected_rows"]))
            row_label = "Rows"
        st.subheader("Progress")
        st.progress(min(progress["fraction"], 1.0))
        cols = st.columns(4)
        cols[0].metric("State", job["state"])
        cols[1].metric(row_label, f"{progress['completed']}/{progress['expected']}")
        cols[2].metric("Errors", progress["errors"])
        cols[3].metric("Run", job["run_id"])
        if job.get("error"):
            st.error(job["error"])
        if job["state"] == "running":
            st.caption("Refresh the page to update progress.")
