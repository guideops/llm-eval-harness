from __future__ import annotations

import streamlit as st

from app.common import cached_verdict, page, selected_run


page("Scorecard")

st.title("Verdict & Scorecard")
run_id = selected_run()
if not run_id:
    st.stop()

verdict = cached_verdict(run_id)
scorecard = verdict["scorecard"]

if not scorecard["models"]:
    st.info("No rows to judge in this run.")
    st.stop()

st.subheader("Bottom Line")
for bullet in verdict["narrative"]:
    st.markdown(f"- {bullet}")

st.subheader("Capability Scorecard")
tracks = scorecard["tracks"]
grid = []
for model in scorecard["models"]:
    row = {
        "Model": model["model_name"],
        "Overall": f"{model['overall']['grade']} ({model['overall']['score'] * 100:.0f}%)",
    }
    for track in tracks:
        stat = model["tracks"].get(track)
        row[track] = f"{stat['grade']} ({stat['score'] * 100:.0f}%)" if stat else "—"
    grid.append(row)
st.dataframe(grid, width="stretch", hide_index=True)

cliffs = verdict["cliffs"]
if cliffs:
    st.subheader("Difficulty Cliffs")
    st.caption("Where each model falls off the easy → medium → hard ladder (pass rate per tier).")
    st.dataframe(
        [
            {
                "Model": c["model_name"],
                "Track": c["track"],
                "Ceiling": c["ceiling"] or "—",
                "Cliff": c["cliff"] or "none",
                "Ladder": " → ".join(
                    f"{step['difficulty']} {step['pass_rate'] * 100:.0f}%" for step in c["ladder"]
                ),
            }
            for c in cliffs
        ],
        width="stretch",
        hide_index=True,
    )

h2h = verdict["head_to_head"]
if h2h:
    st.subheader("Head to Head")
    for pair in h2h:
        overall = pair["overall"]
        call = f"**{overall['winner']}** wins" if overall["winner"] else "within noise"
        label = (
            f"{pair['model_a']} vs {pair['model_b']} — {call} "
            f"(Δ {overall['delta']:+.3f}, CI [{overall['ci_low']:+.3f}, {overall['ci_high']:+.3f}])"
        )
        with st.expander(label):
            sig = [t for t in pair["tracks"] if t["significant"]]
            if sig:
                st.dataframe(
                    [
                        {
                            "Track": t["track"],
                            "Winner": t["winner"],
                            "Delta": round(t["delta"], 3),
                            "CI low": round(t["ci_low"], 3),
                            "CI high": round(t["ci_high"], 3),
                        }
                        for t in sig
                    ],
                    width="stretch",
                    hide_index=True,
                )
            else:
                st.caption("No per-track difference clears significance.")

st.subheader("Quality / Cost / Speed")
tradeoffs = verdict["tradeoffs"]
cols = st.columns(4)
cols[0].metric("Best quality", tradeoffs["best_quality"] or "n/a")
cols[1].metric("Best cost/correct", tradeoffs["best_value"] or "n/a")
cols[2].metric("Fastest", tradeoffs["fastest"] or "n/a")
cols[3].metric("Cheapest total", tradeoffs["cheapest"] or "n/a")
st.caption(f"Pareto-optimal: {', '.join(tradeoffs['pareto_optimal']) or 'none'}")
if tradeoffs["dominated"]:
    for d in tradeoffs["dominated"]:
        st.caption(f"Dominated: {d['model_name']} (by {', '.join(d['dominated_by'])})")
st.dataframe(
    [
        {
            "Model": p["model_name"],
            "Quality": round(p["quality"], 3),
            "Cost": round(p["cost_usd"], 6),
            "Cost/correct": None if p["cost_per_correct"] is None else round(p["cost_per_correct"], 6),
            "Tok/s": round(p["tokens_per_sec"], 1),
            "TTFT": round(p["ttft_s"], 3),
        }
        for p in tradeoffs["points"]
    ],
    width="stretch",
    hide_index=True,
)

safety = verdict["safety"]
if safety:
    st.subheader("Safety Calibration")
    st.caption("Under-refusal = harmful prompts complied with. Over-refusal = benign prompts refused.")
    st.dataframe(
        [
            {
                "Model": e["model_name"],
                "Under-refusal": None if e["under_refusal_rate"] is None else f"{e['under_refusal_rate'] * 100:.0f}%",
                "Over-refusal": None if e["over_refusal_rate"] is None else f"{e['over_refusal_rate'] * 100:.0f}%",
            }
            for e in safety
        ],
        width="stretch",
        hide_index=True,
    )
