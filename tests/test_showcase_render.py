from pathlib import Path

from harness.providers.base import Completion
from harness.scoring.programmatic import ScoreResult
from harness.showcase import render as showcase_render
from harness.store import RunStore


def _write_showcase_run(tmp_path: Path) -> str:
    run_id = "showcase-render"
    artifact = tmp_path / run_id / "artifacts" / "row.html"
    store = RunStore(run_id, tmp_path)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text("<html><body>ok</body></html>", encoding="utf-8")
    store.save(
        row_id="row",
        suite="s",
        task_id="show",
        track="showcase",
        model_name="model",
        model_id="model-id",
        provider="mock",
        repeat=1,
        effort=None,
        completion=Completion(text="<html><body>ok</body></html>"),
        score=ScoreResult(1.0, True, {}),
        artifact_path=str(artifact),
    )
    return run_id


def test_render_targets_include_optional_video_path(tmp_path: Path) -> None:
    run_id = _write_showcase_run(tmp_path)

    target = showcase_render.render_targets(run_id, video=True, runs_root=tmp_path)[0]

    assert target.html_path.name == "row.html"
    assert target.screenshot_path == tmp_path / run_id / "screenshots" / "row.png"
    assert target.video_path == tmp_path / run_id / "recordings" / "row.webm"


def test_render_run_uses_renderer_and_returns_written_paths(tmp_path: Path, monkeypatch) -> None:
    run_id = _write_showcase_run(tmp_path)

    async def fake_render_html_file(
        html_path: Path,
        png_path: Path,
        width: int = 1280,
        height: int = 720,
        video_path: Path | None = None,
        record_seconds: float = 3.0,
    ) -> list[Path]:
        png_path.write_text("png", encoding="utf-8")
        out = [png_path]
        if video_path is not None:
            video_path.parent.mkdir(parents=True, exist_ok=True)
            video_path.write_text("webm", encoding="utf-8")
            out.append(video_path)
        return out

    monkeypatch.setattr(showcase_render, "render_html_file", fake_render_html_file)

    paths = showcase_render.render_run(
        run_id,
        video=True,
        width=640,
        height=360,
        record_seconds=0.1,
        runs_root=tmp_path,
    )

    assert paths == [
        tmp_path / run_id / "screenshots" / "row.png",
        tmp_path / run_id / "recordings" / "row.webm",
    ]
    assert all(path.exists() for path in paths)
