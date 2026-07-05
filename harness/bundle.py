from __future__ import annotations

from pathlib import Path

from harness.failures import export_failures_html, export_failures_markdown
from harness.report.brief import build_brief
from harness.report.static_html import build_report
from harness.review import export_review_csv, export_review_html
from harness.store import RunStore
from harness.transcripts import export_transcripts_html, export_transcripts_markdown


def prepare_bundle(run_id: str, runs_root: Path = Path("runs")) -> dict[str, Path]:
    store = RunStore.open_existing(run_id, runs_root)
    store.export_all()
    report = build_report(run_id, runs_root)
    brief = build_brief(run_id, runs_root)
    review_csv = export_review_csv(run_id, runs_root)
    review_html = export_review_html(run_id, runs_root)
    transcripts_md = export_transcripts_markdown(run_id, runs_root)
    transcripts_html = export_transcripts_html(run_id, runs_root)
    failures_md = export_failures_markdown(run_id, runs_root)
    failures_html = export_failures_html(run_id, runs_root)
    bundle = store.bundle()
    return {
        "results_csv": store.root / "results.csv",
        "results_json": store.root / "results.json",
        "report": report,
        "brief": brief,
        "review_csv": review_csv,
        "review_html": review_html,
        "transcripts_md": transcripts_md,
        "transcripts_html": transcripts_html,
        "failures_md": failures_md,
        "failures_html": failures_html,
        "bundle": bundle,
    }
