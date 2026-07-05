from __future__ import annotations

import streamlit as st

from app.common import (
    cached_baselines,
    cached_indexed_suites,
    cached_regression,
    cached_timeline,
    page,
    set_baseline,
)


page("Timeline")

st.title("Longitudinal Timeline & Regressions")

suites = cached_indexed_suites()
if not suites:
    st.info("No non-mock runs indexed yet. Runs are indexed automatically on export.")
    st.stop()

suite = st.selectbox("Suite", suites)
data = cached_timeline(suite)
baselines = cached_baselines()

st.caption(f"{len(data['runs'])} runs · {len(data['models'])} models · baseline: {baselines.get(suite) or 'none pinned'}")

if not data["models"]:
    st.info("No data for this suite.")
    st.stop()

metric = st.radio(
    "Metric",
    ["avg_score", "pass_rate", "avg_cost", "avg_ttft_s", "avg_tokens_per_sec"],
    horizontal=True,
)

# Build a wide {order: {model: metric}} table for st.line_chart.
run_order = {run_id: i for i, run_id in enumerate(data["runs"])}
chart_rows: dict[int, dict[str, float]] = {i: {} for i in range(len(data["runs"]))}
for model, points in data["models"].items():
    for point in points:
        chart_rows[point["order"]][model] = point[metric]
chart_data = [chart_rows[i] for i in range(len(data["runs"]))]
st.line_chart(chart_data)

st.subheader("Runs")
st.dataframe(
    [
        {
            "run_id": run_id,
            "order": i,
        }
        for i, run_id in enumerate(data["runs"])
    ],
    width="stretch",
    hide_index=True,
)

st.subheader("Per-model trend")
for model, points in data["models"].items():
    with st.expander(f"{model} · latest {points[-1]['avg_score']:.3f}"):
        st.dataframe(
            [
                {
                    "run_id": p["run_id"],
                    "date": p["created_at_utc"],
                    "tasks": p["n_tasks"],
                    "avg_score": round(p["avg_score"], 3),
                    "pass_rate": round(p["pass_rate"], 3),
                    "avg_cost": round(p["avg_cost"], 6),
                    "avg_ttft_s": round(p["avg_ttft_s"], 3),
                    "tok/s": round(p["avg_tokens_per_sec"], 1),
                }
                for p in points
            ],
            width="stretch",
            hide_index=True,
        )

st.divider()
st.subheader("Baseline & Regression Check")

pin_col, _ = st.columns([2, 3])
pin_run = pin_col.selectbox("Pin baseline run", data["runs"], key="pin_run")
if pin_col.button("Pin as baseline"):
    set_baseline(suite, pin_run)
    st.success(f"Pinned {pin_run} as baseline for {suite}.")
    st.rerun()

result = cached_regression(suite)
if result.get("error"):
    st.info(result["error"])
else:
    status = "REGRESSION" if result["has_regression"] else "ok"
    st.markdown(
        f"**{status}** · baseline `{result['baseline_run_id']}` ({result['baseline_source']}) "
        f"→ candidate `{result['candidate_run_id']}`"
    )
    if result["regressions"]:
        for m in result["regressions"]:
            st.error(
                f"REGRESSION {m['model_name']}: {m['base_score']:.3f} → {m['candidate_score']:.3f} "
                f"(Δ {m['delta']:+.3f}, CI [{m['ci_low']:+.3f}, {m['ci_high']:+.3f}])"
            )
    st.dataframe(
        [
            {
                "Model": m["model_name"],
                "Base": round(m["base_score"], 3),
                "Candidate": round(m["candidate_score"], 3),
                "Δ score": round(m["delta"], 3),
                "Significant": "yes" if m["significant"] else "no",
                "Δ cost": f"{m['cost_fraction'] * 100:+.0f}%",
                "Verdict": m["verdict"],
            }
            for m in result["models"]
        ],
        width="stretch",
        hide_index=True,
    )
