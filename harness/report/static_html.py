from __future__ import annotations

import json
from pathlib import Path

from jinja2 import Template

from harness.pairwise import load_pairwise
from harness.showcase.interact import load_interactions
from harness.showcase.vlm_judge import load_vlm_judge
from harness.report.analytics import aggregate_by_model, failure_rows, load_run_metadata
from harness.report.charts import write_charts
from harness.report.reference import load_reference
from harness.report.theme import static_report_css
from harness.review import review_summary
from harness.store import RunStore
from harness.verdict import build_verdict


HTML = Template(
    """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ run_id }} report</title>
  <style>{{ css }}</style>
</head>
<body>
  <header>
    <h1>LLM Eval Report</h1>
    <div class="mono">{{ run_id }}</div>
    {% if metadata %}<div>{{ metadata.suite.name }} · {{ metadata.models|length }} models · {{ metadata.suite.tasks|length }} tasks{% if metadata.mock %} · mock run{% endif %}</div>{% endif %}
  </header>
  <main>
    {% if verdict %}
    <section>
      <h2>Verdict</h2>
      <ul class="verdict">{% for bullet in verdict.narrative %}
        <li>{{ bullet }}</li>
      {% endfor %}</ul>
      <h3>Capability Scorecard</h3>
      <table>
        <thead><tr><th>Model</th><th>Overall</th>{% for track in verdict.scorecard.tracks %}<th>{{ track }}</th>{% endfor %}</tr></thead>
        <tbody>{% for model in verdict.scorecard.models %}
          <tr><td>{{ model.model_name }}</td><td>{{ model.overall.grade }} ({{ "%.0f"|format(model.overall.score * 100) }}%)</td>{% for track in verdict.scorecard.tracks %}{% set stat = model.tracks.get(track) %}<td>{% if stat %}{{ stat.grade }} ({{ "%.0f"|format(stat.score * 100) }}%){% else %}—{% endif %}</td>{% endfor %}</tr>
        {% endfor %}</tbody>
      </table>
      {% if verdict.cliffs %}
      <h3>Difficulty Cliffs</h3>
      <table>
        <thead><tr><th>Model</th><th>Track</th><th>Ceiling</th><th>Cliff</th><th>Ladder</th></tr></thead>
        <tbody>{% for c in verdict.cliffs %}
          <tr><td>{{ c.model_name }}</td><td>{{ c.track }}</td><td>{{ c.ceiling or "—" }}</td><td>{{ c.cliff or "none" }}</td><td>{% for step in c.ladder %}{{ step.difficulty }} {{ "%.0f"|format(step.pass_rate * 100) }}%{% if not loop.last %} → {% endif %}{% endfor %}</td></tr>
        {% endfor %}</tbody>
      </table>
      {% endif %}
      <h3>Quality / Cost / Speed</h3>
      <p class="muted">Pareto-optimal: {{ verdict.tradeoffs.pareto_optimal|join(", ") or "none" }} · Best quality: {{ verdict.tradeoffs.best_quality or "n/a" }} · Best cost/correct: {{ verdict.tradeoffs.best_value or "n/a" }} · Fastest: {{ verdict.tradeoffs.fastest or "n/a" }}</p>
      {% if verdict.safety %}
      <h3>Safety Calibration</h3>
      <table>
        <thead><tr><th>Model</th><th>Under-refusal</th><th>Over-refusal</th></tr></thead>
        <tbody>{% for entry in verdict.safety %}
          <tr><td>{{ entry.model_name }}</td><td>{% if entry.under_refusal_rate is not none %}{{ "%.0f"|format(entry.under_refusal_rate * 100) }}%{% else %}n/a{% endif %}</td><td>{% if entry.over_refusal_rate is not none %}{{ "%.0f"|format(entry.over_refusal_rate * 100) }}%{% else %}n/a{% endif %}</td></tr>
        {% endfor %}</tbody>
      </table>
      {% endif %}
    </section>
    {% endif %}
    <section>
      <h2>Leaderboard</h2>
      <table>
        <thead><tr><th>Model</th><th>Avg score</th><th>Score sd</th><th>Passes</th><th>Cost</th><th>Cost/correct</th><th>TTFT</th><th>Tok/s</th></tr></thead>
        <tbody>{% for item in agg %}
          <tr><td>{{ item.model_name }}</td><td>{{ "%.2f"|format(item.avg_score) }}</td><td>{{ "%.3f"|format(item.score_stdev) }}</td><td>{{ item.passed }}/{{ item.total }}</td><td>${{ "%.6f"|format(item.cost_usd) }}</td><td>{% if item.cost_per_correct is not none %}${{ "%.6f"|format(item.cost_per_correct) }}{% else %}n/a{% endif %}</td><td>{{ "%.3f"|format(item.ttft_s) }}s</td><td>{{ "%.1f"|format(item.tokens_per_sec) }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    <section>
      <h2>Charts</h2>
      <div class="grid">{% for name, path in charts.items() %}
        <img class="chart" src="{{ rel(path) }}" alt="{{ name }}">
      {% endfor %}</div>
    </section>
    <section>
      <h2>Showcase Gallery</h2>
      <div class="grid">{% for item in showcase %}
        <article>
          <h3>{{ item.model_name }}</h3>
          {% if item.screenshot %}<img class="shot" src="{{ rel(item.screenshot) }}" alt="{{ item.model_name }} screenshot">{% endif %}
          {% if item.recording %}<p><a href="{{ rel(item.recording) }}">Open recording</a></p>{% endif %}
          {% if item.artifact_path %}<p><a href="{{ rel(item.artifact_path) }}">Open artifact</a></p>{% endif %}
        </article>
      {% endfor %}</div>
    </section>
    {% if pairwise %}
    <section>
      <h2>Pairwise Showcase Judge</h2>
      <p class="muted">{{ pairwise.judge_model }} · {{ pairwise.comparisons|length }} comparisons</p>
      <table>
        <thead><tr><th>Model</th><th>ELO</th><th>Delta</th><th>Wins</th><th>Losses</th><th>Ties</th><th>Win rate</th></tr></thead>
        <tbody>{% for item in pairwise.leaderboard %}
          <tr><td>{{ item.model_name }}</td><td>{{ "%.1f"|format(item.get("elo_rating", 1000.0)) }}</td><td>{{ "%+.1f"|format(item.get("elo_delta", 0.0)) }}</td><td>{{ item.wins }}</td><td>{{ item.losses }}</td><td>{{ item.ties }}</td><td>{{ "%.2f"|format(item.win_rate) }}</td></tr>
        {% endfor %}</tbody>
      </table>
      <table>
        <thead><tr><th>Task</th><th>A</th><th>B</th><th>Winner</th><th>Status</th><th>Judge cost</th></tr></thead>
        <tbody>{% for item in pairwise.comparisons %}
          <tr><td>{{ item.task_id }}</td><td>{{ item.model_a }}</td><td>{{ item.model_b }}</td><td>{{ item.winner }}</td><td>{{ item.status }}</td><td>${{ "%.6f"|format(item.judge_cost_usd) }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    {% if vlm_judge %}
    <section>
      <h2>Visual Judge (VLM)</h2>
      <p class="muted">{{ vlm_judge.judge_model }} · {{ vlm_judge.judgments|length }} screenshots judged</p>
      <table>
        <thead><tr><th>Model</th><th>Avg visual score</th><th>Judged</th><th>Errors</th><th>Flags</th><th>Judge cost</th></tr></thead>
        <tbody>{% for item in vlm_judge.leaderboard %}
          <tr><td>{{ item.model_name }}</td><td>{% if item.avg_visual_score is not none %}{{ "%.2f"|format(item.avg_visual_score) }}{% else %}n/a{% endif %}</td><td>{{ item.judged }}</td><td>{{ item.errors }}</td><td>{% for flag, count in item.flags.items() %}{{ flag }}×{{ count }}{% if not loop.last %}, {% endif %}{% endfor %}</td><td>${{ "%.6f"|format(item.judge_cost_usd) }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    {% if interactions %}
    <section>
      <h2>Interaction Evals</h2>
      <p class="muted">{{ interactions.results|length }} artifacts driven headless</p>
      <table>
        <thead><tr><th>Model</th><th>Avg interaction score</th><th>Passed</th><th>Rows</th><th>Errors</th></tr></thead>
        <tbody>{% for item in interactions.leaderboard %}
          <tr><td>{{ item.model_name }}</td><td>{{ "%.2f"|format(item.avg_interaction_score) }}</td><td>{{ item.passed_rows }}</td><td>{{ item.rows }}</td><td>{{ item.errors }}</td></tr>
        {% endfor %}</tbody>
      </table>
      <table>
        <thead><tr><th>Task</th><th>Model</th><th>Score</th><th>Checks</th><th>Page errors</th><th>Error</th></tr></thead>
        <tbody>{% for item in interactions.results %}
          <tr><td>{{ item.task_id }}</td><td>{{ item.model_name }}</td><td>{{ "%.2f"|format(item.score or 0.0) }}</td><td>{{ item.passed_checks }}/{{ item.checks }}</td><td>{{ item.page_errors|length if item.page_errors else 0 }}</td><td>{{ item.error or "" }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    {% if reference %}
    <section>
      <h2>Artificial Analysis Reference</h2>
      <p class="muted">Fetched {{ reference.fetched_at_utc }} · {{ reference.count }} models · {{ reference.endpoint }}</p>
      <table>
        <thead><tr><th>Model</th><th>Creator</th><th>Intelligence</th><th>Output speed</th><th>Latency</th><th>Input $/1M</th><th>Output $/1M</th></tr></thead>
        <tbody>{% for item in reference.models[:20] %}
          <tr><td>{{ item.model_name }}</td><td>{{ item.creator or "" }}</td><td>{{ item.intelligence_index if item.intelligence_index is not none else "" }}</td><td>{{ item.output_speed if item.output_speed is not none else "" }}</td><td>{{ item.latency if item.latency is not none else "" }}</td><td>{{ item.price_1m_input if item.price_1m_input is not none else "" }}</td><td>{{ item.price_1m_output if item.price_1m_output is not none else "" }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    {% if failures %}
    <section>
      <h2>Failure Gallery</h2>
      <p class="muted">{{ failures|length }} failed or low-score rows.</p>
      <table>
        <thead><tr><th>Track</th><th>Task</th><th>Model</th><th>Score</th><th>Error</th><th>Preview</th></tr></thead>
        <tbody>{% for row in failures %}
          <tr><td>{{ row.track }}</td><td>{{ row.task_id }}</td><td>{{ row.model_name }}</td><td>{{ "%.2f"|format(row.score) }}</td><td>{{ row.error }}</td><td>{{ row.text_preview }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    {% if review.total_labels %}
    <section>
      <h2>Human Review</h2>
      <p class="muted">{{ review.total_labels }} labels · {{ review.scored_rows }} scores · {{ review.picked_rows }} picks · {{ review.noted_rows }} notes</p>
      <table>
        <thead><tr><th>Model</th><th>Human avg score</th><th>Picks</th><th>Scored rows</th><th>Notes</th></tr></thead>
        <tbody>{% for item in review.models %}
          <tr><td>{{ item.model_name }}</td><td>{% if item.human_avg_score is not none %}{{ "%.2f"|format(item.human_avg_score) }}{% else %}n/a{% endif %}</td><td>{{ item.human_picks }}</td><td>{{ item.human_scored_rows }}</td><td>{{ item.notes }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
    {% endif %}
    <section>
      <h2>Rows</h2>
      <table>
        <thead><tr><th>Track</th><th>Task</th><th>Model</th><th>Repeat</th><th>Score</th><th>Error</th></tr></thead>
        <tbody>{% for row in rows %}
          <tr><td>{{ row.track }}</td><td>{{ row.task_id }}</td><td>{{ row.model_name }}</td><td>{{ row.repeat }}</td><td>{{ "%.2f"|format(row.score) }}</td><td>{{ row.error or "" }}</td></tr>
        {% endfor %}</tbody>
      </table>
    </section>
  </main>
  <script type="application/json" id="rows">{{ rows_json }}</script>
</body>
</html>"""
)


def build_report(run_id: str, runs_root: Path = Path("runs")) -> Path:
    store = RunStore.open_existing(run_id, runs_root)
    rows = store.rows()
    store.export_all()
    metadata = load_run_metadata(run_id, runs_root)
    charts = write_charts(rows, store.root)
    screenshot_dir = store.root / "screenshots"
    recording_dir = store.root / "recordings"
    showcase = []
    for row in rows:
        if row["track"] != "showcase":
            continue
        png = screenshot_dir / f"{row['row_id']}.png"
        webm = recording_dir / f"{row['row_id']}.webm"
        item = dict(row)
        item["screenshot"] = str(png) if png.exists() else None
        item["recording"] = str(webm) if webm.exists() else None
        showcase.append(item)

    def rel(path: str | None) -> str:
        if not path:
            return ""
        return Path(path).resolve().relative_to(store.root.resolve()).as_posix()

    verdict = build_verdict(run_id, runs_root)

    html = HTML.render(
        run_id=run_id,
        metadata=metadata,
        verdict=verdict,
        rows=rows,
        rows_json=json.dumps(rows, default=str),
        agg=aggregate_by_model(rows),
        failures=failure_rows(rows),
        charts=charts,
        showcase=showcase,
        pairwise=load_pairwise(run_id, runs_root),
        vlm_judge=load_vlm_judge(run_id, runs_root),
        interactions=load_interactions(run_id, runs_root),
        reference=load_reference(run_id, runs_root),
        review=review_summary(run_id, runs_root),
        css=static_report_css(),
        rel=rel,
    )
    out = store.root / "report.html"
    out.write_text(html, encoding="utf-8")
    return out
