from __future__ import annotations

import streamlit as st

from app.common import cached_run_comparison, cached_runs, page, prepare_delta_brief, prepare_run_comparison


page("Runs")

st.title("Run Comparison")
runs = cached_runs()
if len(runs) < 2:
    st.info("At least two runs are needed for run-to-run comparison.")
    st.stop()

default_candidate = 0
default_base = 1 if len(runs) > 1 else 0
cols = st.columns(2)
base = cols[0].selectbox("Baseline", runs, index=default_base)
candidate = cols[1].selectbox("Candidate", runs, index=default_candidate)

if base == candidate:
    st.warning("Choose two different runs.")
    st.stop()

data = cached_run_comparison(base, candidate)
delta = data["summary_delta"]
metric_cols = st.columns(4)
metric_cols[0].metric("Avg score delta", f"{delta['avg_score']:+.3f}")
metric_cols[1].metric("Passed delta", f"{delta['passed']:+d}")
metric_cols[2].metric("Cost delta", f"${delta['total_cost']:+.6f}")
metric_cols[3].metric("Rows delta", f"{delta['rows']:+d}")

mismatches = data.get("fingerprint_mismatches", [])
if mismatches:
    st.error(
        f"{len(mismatches)} task(s) changed prompt/scorer between runs — deltas on those rows compare "
        "different questions."
    )
    st.dataframe(mismatches, width="stretch", hide_index=True)

deltas = data.get("model_deltas", [])
if deltas:
    st.subheader("Per-Model Significance")
    st.caption("Bootstrap 95% CI on candidate minus baseline mean score. Deltas whose CI includes zero are within noise.")
    st.dataframe(
        [
            {
                "model_name": row["model_name"],
                "delta": f"{row['delta']:+.3f}",
                "ci": f"[{row['ci_low']:+.3f}, {row['ci_high']:+.3f}]",
                "n": f"{row['n_base']}→{row['n_candidate']}",
                "verdict": "significant" if row["significant"] else "within noise",
            }
            for row in deltas
        ],
        width="stretch",
        hide_index=True,
    )

if st.button("Export comparison", type="primary"):
    paths = prepare_run_comparison(base, candidate)
    st.success(f"Wrote {paths['json']} and {paths['csv']}")
if st.button("Export delta brief"):
    path = prepare_delta_brief(base, candidate)
    st.success(f"Wrote {path}")

left, right = st.columns(2)
with left:
    st.subheader("Improvements")
    st.dataframe(data["improvements"], width="stretch", hide_index=True)
with right:
    st.subheader("Regressions")
    st.dataframe(data["regressions"], width="stretch", hide_index=True)

st.subheader("All Matched Rows")
status = st.multiselect("Status", sorted({row["status"] for row in data["rows"]}))
rows = data["rows"]
if status:
    rows = [row for row in rows if row["status"] in status]
st.dataframe(rows, width="stretch", hide_index=True)

st.subheader("Video Notes")
if data["improvements"]:
    top = data["improvements"][0]
    st.write(f"Biggest improvement: {top['model_name']} on {top['task_id']} ({top['delta_score']:+.3f}).")
if data["regressions"]:
    top = data["regressions"][0]
    st.write(f"Biggest regression: {top['model_name']} on {top['task_id']} ({top['delta_score']:+.3f}).")
if not data["improvements"] and not data["regressions"]:
    st.write("No matched-row score movement; focus on row coverage, cost, or latency changes.")
