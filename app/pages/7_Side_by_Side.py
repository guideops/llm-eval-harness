from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from app.common import cached_analytics, cached_runs, format_cost, page

page("Side by Side")

st.title("Side by Side")
st.caption("Pin a baseline model or run on the left, candidate on the right. Same task, rendered output.")

runs = cached_runs()
if not runs:
    st.info("No runs yet. Launch one from New Run or use the CLI.")
    st.stop()

pick_cols = st.columns(2)
with pick_cols[0]:
    left_run = st.selectbox("Baseline run", runs, index=min(1, len(runs) - 1), key="sbs_left_run")
with pick_cols[1]:
    right_run = st.selectbox("Candidate run", runs, index=0, key="sbs_right_run")

left_data = cached_analytics(left_run)
right_data = cached_analytics(right_run)

shared_tasks = sorted(
    {row["task_id"] for row in left_data["rows"]} & {row["task_id"] for row in right_data["rows"]}
)
if not shared_tasks:
    st.warning("Selected runs share no task ids.")
    st.stop()

task_id = st.selectbox("Task", shared_tasks)

left_rows = [row for row in left_data["rows"] if row["task_id"] == task_id]
right_rows = [row for row in right_data["rows"] if row["task_id"] == task_id]

model_cols = st.columns(2)
with model_cols[0]:
    left_model = st.selectbox("Baseline model", sorted({row["model_name"] for row in left_rows}), key="sbs_left_model")
with model_cols[1]:
    right_model = st.selectbox("Candidate model", sorted({row["model_name"] for row in right_rows}), key="sbs_right_model")


def pick_row(rows: list[dict[str, Any]], model: str) -> dict[str, Any] | None:
    matches = [row for row in rows if row["model_name"] == model]
    return matches[0] if matches else None


def fingerprint(row: dict[str, Any] | None) -> str | None:
    return row.get("task_fingerprint") if row else None


left_row = pick_row(left_rows, left_model)
right_row = pick_row(right_rows, right_model)

if left_row is None or right_row is None:
    st.warning("Missing row for one side.")
    st.stop()

if fingerprint(left_row) and fingerprint(right_row) and fingerprint(left_row) != fingerprint(right_row):
    st.error("Task prompt changed between runs (fingerprint mismatch). This is not an apples-to-apples comparison.")


def metrics_strip(row: dict[str, Any]) -> None:
    ttft = row.get("ttft_s")
    mode = row.get("failure_mode") or ("none" if row.get("passed") else "?")
    verdict = "✅ pass" if row.get("passed") else f"❌ {mode}"
    st.markdown(
        f"**{verdict}** · score {float(row['score'] or 0):.2f} · "
        f"{format_cost(float(row.get('cost_usd') or 0))} · "
        f"TTFT {f'{float(ttft):.2f}s' if ttft else '–'}"
    )


def render_output(row: dict[str, Any], height: int) -> None:
    artifact = row.get("artifact_path")
    if artifact and Path(artifact).exists():
        components.html(Path(artifact).read_text(encoding="utf-8"), height=height, scrolling=True)
    elif row.get("error"):
        st.error(row["error"])
    else:
        st.code(row.get("text") or "(empty output)", language=None)


height = st.slider("Render height", 300, 1200, 600, 50)

view_cols = st.columns(2, gap="medium")
with view_cols[0]:
    st.subheader(left_model)
    st.caption(f"run {left_run}")
    metrics_strip(left_row)
    render_output(left_row, height)
with view_cols[1]:
    st.subheader(right_model)
    st.caption(f"run {right_run}")
    metrics_strip(right_row)
    render_output(right_row, height)

with st.expander("Prompt"):
    left_meta = (left_data.get("metadata") or {}).get("suite", {})
    task = next((t for t in left_meta.get("tasks", []) if t.get("id") == task_id), None)
    if task:
        st.code(task.get("prompt", ""), language=None)
    else:
        st.caption("Prompt not found in run metadata.")
