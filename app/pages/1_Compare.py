from __future__ import annotations

import streamlit as st

from app.common import cached_analytics, cached_reference, page, selected_run


page("Compare")

st.title("Compare")
run_id = selected_run()
if not run_id:
    st.stop()

data = cached_analytics(run_id)
models = data["models"]

st.subheader("Model Leaderboard")
st.dataframe(models, width="stretch", hide_index=True)

left, right = st.columns(2)
with left:
    st.subheader("Quality vs Cost")
    chart_rows = [
        {"cost_usd": item["cost_usd"], "avg_score": item["avg_score"], "model": item["model_name"]}
        for item in models
    ]
    st.scatter_chart(chart_rows, x="cost_usd", y="avg_score", color="model", height=320)

with right:
    st.subheader("Output Speed")
    speed_rows = [{"model": item["model_name"], "tokens_per_sec": item["tokens_per_sec"]} for item in models]
    st.bar_chart(speed_rows, x="model", y="tokens_per_sec", height=320)

left, right = st.columns(2)
with left:
    st.subheader("Cost Per Correct")
    cost_rows = [
        {
            "model": item["model_name"],
            "cost_per_correct": item["cost_per_correct"] or 0.0,
        }
        for item in models
    ]
    st.bar_chart(cost_rows, x="model", y="cost_per_correct", height=320)

with right:
    st.subheader("Reliability")
    reliability_rows = [
        {
            "model": item["model_name"],
            "score_stdev": item.get("score_stdev", 0.0),
        }
        for item in models
    ]
    st.bar_chart(reliability_rows, x="model", y="score_stdev", height=320)

st.subheader("Capability by Track")
capability_rows = [
    {
        "model": item["model_name"],
        "track": item["track"],
        "avg_score": item["avg_score"],
        "pass_rate": item["pass_rate"],
        "passed": item["passed"],
        "total": item["total"],
    }
    for item in data.get("capabilities", [])
]
if capability_rows:
    st.bar_chart(capability_rows, x="track", y="avg_score", color="model", height=360)
    st.dataframe(capability_rows, width="stretch", hide_index=True)

classification = data.get("classification") or {}
if classification:
    st.subheader("Classification Metrics")
    summary_rows = [
        {
            "model": model,
            "accuracy": report["accuracy"],
            "macro_f1": report["macro_f1"],
            "n": report["total"],
        }
        for model, report in classification.items()
    ]
    st.dataframe(summary_rows, width="stretch", hide_index=True)
    picked = st.selectbox("Confusion matrix", sorted(classification))
    report = classification[picked]
    labels = report["labels"]
    matrix = [
        {"expected": expected, **{label: report["confusion"].get(expected, {}).get(label, 0) for label in labels}}
        for expected in labels
    ]
    st.dataframe(matrix, width="stretch", hide_index=True)
    st.dataframe(report["per_class"], width="stretch", hide_index=True)

reference = cached_reference(run_id)
if reference:
    st.subheader("Artificial Analysis Reference")
    st.caption(f"Fetched {str(reference.get('fetched_at_utc', ''))[:19]} · {reference.get('count', 0)} models")
    reference_rows = [{k: v for k, v in item.items() if k != "raw"} for item in reference.get("models", [])]
    st.dataframe(reference_rows, width="stretch", hide_index=True)

st.subheader("Rows")
track = st.multiselect("Track", sorted({row["track"] for row in data["rows"]}))
model = st.multiselect("Model", sorted({row["model_name"] for row in data["rows"]}))
rows = data["rows"]
if track:
    rows = [row for row in rows if row["track"] in track]
if model:
    rows = [row for row in rows if row["model_name"] in model]
st.dataframe(rows, width="stretch", hide_index=True)
