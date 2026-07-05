from __future__ import annotations

import streamlit as st

from app.common import artifact_path, cached_analytics, cached_pairwise, page, selected_run


page("Showcase")

st.title("Showcase")
run_id = selected_run()
if not run_id:
    st.stop()

data = cached_analytics(run_id)
rows = [row for row in data["rows"] if row["track"] == "showcase"]

if not rows:
    st.info("This run has no showcase artifacts.")
    st.stop()

model = st.selectbox("Model", [row["model_name"] for row in rows])
row = next(item for item in rows if item["model_name"] == model)
path = artifact_path(row.get("artifact_path"))

cols = st.columns(4)
cols[0].metric("Score", f"{row['score']:.2f}")
cols[1].metric("Cost", f"${float(row['cost_usd'] or 0):.6f}")
cols[2].metric("Total", f"{float(row['total_s'] or 0):.2f}s")
cols[3].metric("Tok/s", f"{float(row['tokens_per_sec'] or 0):.1f}")

if not path:
    st.warning("No artifact file found for this row.")
    st.stop()

html = path.read_text(encoding="utf-8")
st.iframe(path.resolve(), height=640)
recording = path.parents[1] / "recordings" / f"{row['row_id']}.webm"
if recording.exists():
    st.video(str(recording.resolve()))

with st.expander("Source"):
    st.code(html, language="html")

pairwise = cached_pairwise(run_id)
if pairwise:
    st.subheader("Pairwise Judge")
    pairwise_cols = st.columns(3)
    pairwise_cols[0].metric("Comparisons", len(pairwise.get("comparisons", [])))
    pairwise_cols[1].metric("Judge", pairwise.get("judge_model", ""))
    pairwise_cols[2].metric("Updated", str(pairwise.get("updated_at_utc", ""))[:19])

    leaderboard = pairwise.get("leaderboard", [])
    if leaderboard:
        st.dataframe(
            [
                {
                    "model": item["model_name"],
                    "elo": item.get("elo_rating", 1000.0),
                    "delta": item.get("elo_delta", 0.0),
                    "wins": item["wins"],
                    "losses": item["losses"],
                    "ties": item["ties"],
                    "win_rate": item["win_rate"],
                    "comparisons": item["comparisons"],
                }
                for item in leaderboard
            ],
            width="stretch",
            hide_index=True,
        )

    comparisons = pairwise.get("comparisons", [])
    if comparisons:
        task_options = ["all"] + sorted({item["task_id"] for item in comparisons})
        selected_task = st.selectbox("Pairwise task", task_options)
        filtered = comparisons
        if selected_task != "all":
            filtered = [item for item in comparisons if item["task_id"] == selected_task]
        st.dataframe(
            [
                {
                    "task_id": item["task_id"],
                    "model_a": item["model_a"],
                    "model_b": item["model_b"],
                    "winner": item["winner"],
                    "status": item["status"],
                    "wins_a": item["wins_a"],
                    "wins_b": item["wins_b"],
                    "ties": item["ties"],
                    "judge_cost_usd": item["judge_cost_usd"],
                }
                for item in filtered
            ],
            width="stretch",
            hide_index=True,
        )
        for item in filtered:
            label = f"{item['model_a']} vs {item['model_b']} · winner: {item['winner']}"
            with st.expander(label):
                st.json(item.get("judgments", []))
