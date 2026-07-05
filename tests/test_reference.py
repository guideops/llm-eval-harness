from pathlib import Path

from harness.report.reference import load_reference, normalize_artificial_analysis, write_reference_snapshot


def test_normalize_artificial_analysis_handles_nested_payload() -> None:
    payload = {
        "data": {
            "items": [
                {
                    "name": "Model A",
                    "slug": "lab/model-a",
                    "creator": "Lab",
                    "metrics": {"intelligence_index": "55.5", "output_speed": 123},
                    "pricing": {"price_1m_input": "1.25", "price_1m_output": "5"},
                }
            ]
        }
    }
    rows = normalize_artificial_analysis(payload)
    assert rows[0]["model_name"] == "Model A"
    assert rows[0]["intelligence_index"] == 55.5
    assert rows[0]["output_speed"] == 123.0
    assert rows[0]["price_1m_input"] == 1.25


def test_write_reference_snapshot_exports_json_and_csv(tmp_path: Path) -> None:
    payload = {"models": [{"display_name": "Model B", "id": "model-b", "provider": "Lab B", "score": 42}]}
    path = write_reference_snapshot("reference-run", payload, runs_root=tmp_path)
    csv_path = tmp_path / "reference-run" / "reference" / "artificial_analysis.csv"
    snapshot = load_reference("reference-run", tmp_path)

    assert path.exists()
    assert csv_path.exists()
    assert snapshot is not None
    assert snapshot["count"] == 1
    assert snapshot["models"][0]["creator"] == "Lab B"
