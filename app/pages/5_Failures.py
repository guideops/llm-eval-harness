from __future__ import annotations

import streamlit as st

from app.common import artifact_path, cached_analytics, cached_raw_score_details, page, selected_run


page("Failures")

st.title("Failure Gallery")
run_id = selected_run()
if not run_id:
    st.stop()

data = cached_analytics(run_id)
failures = data.get("failures", [])

if not failures:
    st.info("No failed or low-score rows in this run.")
    st.stop()

mode_counts = data.get("failure_modes", [])
if mode_counts:
    st.subheader("Failure Modes")
    st.dataframe(mode_counts, width="stretch", hide_index=True)

filters = st.columns(4)
track = filters[0].multiselect("Track", sorted({row["track"] for row in failures}))
model = filters[1].multiselect("Model", sorted({row["model_name"] for row in failures}))
mode = filters[2].multiselect("Failure mode", sorted({row.get("failure_mode") or "" for row in failures} - {""}))
max_score = filters[3].slider("Max score", min_value=0.0, max_value=1.0, value=1.0, step=0.05)

rows = failures
if track:
    rows = [row for row in rows if row["track"] in track]
if model:
    rows = [row for row in rows if row["model_name"] in model]
if mode:
    rows = [row for row in rows if (row.get("failure_mode") or "") in mode]
rows = [row for row in rows if float(row["score"]) <= max_score]

st.dataframe(
    [
        {
            "track": row["track"],
            "task_id": row["task_id"],
            "model_name": row["model_name"],
            "failure_mode": row.get("failure_mode") or "",
            "score": row["score"],
            "passed": row["passed"],
            "error": row["error"],
            "preview": row["text_preview"],
        }
        for row in rows
    ],
    width="stretch",
    hide_index=True,
)

all_rows = {row["row_id"]: row for row in data["rows"]}
for row in rows:
    source = all_rows.get(row["row_id"], row)
    label = f"{row['track']} / {row['task_id']} · {row['model_name']} · score {row['score']:.2f}"
    with st.expander(label):
        cols = st.columns(5)
        cols[0].metric("Passed", "yes" if row["passed"] else "no")
        cols[1].metric("Score", f"{row['score']:.2f}")
        cols[2].metric("Cost", f"${float(row['cost_usd'] or 0):.6f}")
        cols[3].metric("Failure mode", row.get("failure_mode") or "?")
        cols[4].metric("Track", row["track"])
        if row.get("error"):
            st.error(row["error"])
        details = cached_raw_score_details(source.get("raw_path"))
        if details:
            st.json(details)
        path = artifact_path(row.get("artifact_path"))
        if path:
            st.link_button("Open artifact", str(path.resolve()))
        st.code(source.get("text") or "", language="markdown")
