from __future__ import annotations

import streamlit as st

from app.common import cached_analytics, cached_human_labels, cached_raw_score_details, page, selected_run


page("Transcripts")

st.title("Transcripts")
run_id = selected_run()
if not run_id:
    st.stop()

data = cached_analytics(run_id)
rows = data["rows"]
human_labels = cached_human_labels(run_id)

filters = st.columns(3)
track = filters[0].multiselect("Track", sorted({row["track"] for row in rows}))
model = filters[1].multiselect("Model", sorted({row["model_name"] for row in rows}))
passed = filters[2].selectbox("Status", ["all", "passed", "failed"])

if track:
    rows = [row for row in rows if row["track"] in track]
if model:
    rows = [row for row in rows if row["model_name"] in model]
if passed != "all":
    expected = passed == "passed"
    rows = [row for row in rows if bool(row["passed"]) is expected]

for row in rows:
    human = human_labels.get(row["row_id"], {})
    suffix = ""
    if human.get("human_pick") is True:
        suffix = " · human pick"
    elif human.get("human_score") is not None:
        suffix = f" · human {float(human['human_score']):.2f}"
    label = f"{row['track']} / {row['task_id']} · {row['model_name']} · score {row['score']:.2f}{suffix}"
    with st.expander(label):
        cols = st.columns(5)
        cols[0].metric("Input", row["input_tokens"] or 0)
        cols[1].metric("Output", row["output_tokens"] or 0)
        cols[2].metric("Cost", f"${float(row['cost_usd'] or 0):.6f}")
        cols[3].metric("TTFT", f"{float(row['ttft_s'] or 0):.3f}s")
        cols[4].metric("Tok/s", f"{float(row['tokens_per_sec'] or 0):.1f}")
        if human:
            review_cols = st.columns(3)
            review_cols[0].metric("Human score", human.get("human_score", ""))
            review_cols[1].metric("Human pick", "yes" if human.get("human_pick") is True else "no")
            review_cols[2].write(human.get("notes") or "")
        if row.get("error"):
            st.error(row["error"])
        score_details = cached_raw_score_details(row.get("raw_path"))
        if score_details:
            with st.expander("Score details"):
                st.json(score_details)
        st.code(row["text"] or "", language="markdown")
