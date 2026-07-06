from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import api.main as api_main
from tests.test_longitudinal import _tasks, make_run


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    runs_root = tmp_path / "runs"
    make_run(runs_root, "base", "smoke", "2026-01-01T00:00:00+00:00", _tasks("a", 1.0, 0.001, 6))
    make_run(runs_root, "cand", "smoke", "2026-01-02T00:00:00+00:00", _tasks("a", 0.0, 0.001, 6))
    monkeypatch.setattr(api_main, "RUNS_ROOT", runs_root)
    return TestClient(api_main.app)


def test_runs_list(client: TestClient) -> None:
    response = client.get("/api/runs")
    assert response.status_code == 200
    runs = response.json()
    assert {run["run_id"] for run in runs} == {"base", "cand"}
    assert all(run["suite"] == "smoke" for run in runs)


def test_analytics_strips_text(client: TestClient) -> None:
    response = client.get("/api/runs/base/analytics")
    assert response.status_code == 200
    data = response.json()
    assert data["summary"]["rows"] == 6
    row = data["rows"][0]
    assert "text" not in row
    assert "text_preview" in row


def test_row_detail_includes_text(client: TestClient) -> None:
    analytics = client.get("/api/runs/base/analytics").json()
    row_id = analytics["rows"][0]["row_id"]
    response = client.get(f"/api/runs/base/rows/{row_id}")
    assert response.status_code == 200
    assert response.json()["text"] == "x"
    assert client.get("/api/runs/base/rows/nope").status_code == 404


def test_verdict_endpoint(client: TestClient) -> None:
    response = client.get("/api/runs/base/verdict")
    assert response.status_code == 200
    data = response.json()
    assert data["scorecard"]["models"][0]["model_name"] == "a"
    assert data["narrative"]


def test_missing_run_404(client: TestClient) -> None:
    assert client.get("/api/runs/ghost/analytics").status_code == 404


def test_file_serving_and_traversal_guard(client: TestClient) -> None:
    ok = client.get("/api/runs/base/files/results.json")
    assert ok.status_code == 200
    evil = client.get("/api/runs/base/files/..%2F..%2Fpyproject.toml")
    assert evil.status_code == 404


def test_compare_endpoint(client: TestClient) -> None:
    response = client.get("/api/compare", params={"base": "base", "candidate": "cand"})
    assert response.status_code == 200
    assert response.json()["summary_delta"]["avg_score"] < 0


def test_timeline_and_regression(client: TestClient) -> None:
    suites = client.get("/api/timeline/suites").json()
    assert suites == ["smoke"]
    tl = client.get("/api/timeline/smoke").json()
    assert tl["runs"] == ["base", "cand"]
    regression = client.get("/api/regression/smoke").json()
    assert regression["has_regression"] is True


def test_baseline_pin(client: TestClient) -> None:
    response = client.post("/api/baselines", json={"suite": "smoke", "run_id": "base"})
    assert response.status_code == 200
    assert response.json() == {"smoke": "base"}
    assert client.get("/api/baselines").json() == {"smoke": "base"}


def test_suites_and_models_endpoints(client: TestClient) -> None:
    suites = client.get("/api/suites").json()
    assert any(s.get("name") == "smoke" for s in suites) or suites  # repo suites dir
    models = client.get("/api/models").json()
    assert isinstance(models, list) and models
    efforts = client.get("/api/efforts").json()
    assert "high" in efforts
