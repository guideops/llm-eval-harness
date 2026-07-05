from pathlib import Path

from harness.providers.base import Completion
from harness.report.charts import write_charts
from harness.report.static_html import build_report
from harness.report.theme import static_report_css, streamlit_css
from harness.scoring.programmatic import ScoreResult
from harness.store import RunStore


def test_theme_css_uses_product_tokens() -> None:
    app_css = streamlit_css()
    report_css = static_report_css()

    assert "--eval-primary" in app_css
    assert "oklch" in app_css
    assert "--primary" in report_css
    assert "border-bottom:4px solid var(--primary)" in report_css


def test_static_report_includes_theme_css(tmp_path: Path) -> None:
    store = RunStore("theme-report", tmp_path)
    store.save(
        row_id="row",
        suite="s",
        task_id="task",
        track="reasoning",
        model_name="model",
        model_id="model",
        provider="mock",
        repeat=1,
        effort=None,
        completion=Completion(text="42"),
        score=ScoreResult(1.0, True),
    )

    path = build_report("theme-report", tmp_path)
    html = path.read_text(encoding="utf-8")

    assert "--primary" in html
    assert "LLM Eval Report" in html


def test_chart_svg_uses_theme_palette(tmp_path: Path) -> None:
    charts = write_charts(
        [
            {
                "model_name": "model",
                "track": "reasoning",
                "task_id": "task",
                "score": 1.0,
                "passed": 1,
                "cost_usd": 0.1,
                "ttft_s": 0.1,
                "total_s": 1.0,
                "tokens_per_sec": 10,
            }
        ],
        tmp_path,
    )
    svg = Path(charts["quality_cost"]).read_text(encoding="utf-8")

    assert "#2563eb" in svg
    assert "#17202a" in svg
