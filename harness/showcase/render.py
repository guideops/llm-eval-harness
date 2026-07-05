from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path

from harness.store import RunStore


@dataclass(frozen=True)
class RenderTarget:
    html_path: Path
    screenshot_path: Path
    video_path: Path | None = None


async def render_html_file(
    html_path: Path,
    png_path: Path,
    width: int = 1280,
    height: int = 720,
    video_path: Path | None = None,
    record_seconds: float = 3.0,
) -> list[Path]:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Install render support with `uv sync --extra render`.") from exc

    written: list[Path] = []
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        viewport = {"width": width, "height": height}
        context = None
        if video_path is not None:
            video_path.parent.mkdir(parents=True, exist_ok=True)
            context = await browser.new_context(
                viewport=viewport,
                record_video_dir=str(video_path.parent),
                record_video_size=viewport,
            )
            page = await context.new_page()
        else:
            page = await browser.new_page(viewport=viewport)
        try:
            await page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
            if record_seconds > 0:
                await page.wait_for_timeout(int(record_seconds * 1000))
            await page.screenshot(path=str(png_path), full_page=True)
            written.append(png_path)
            if video_path is not None and page.video is not None:
                video = page.video
                await page.close()
                await video.save_as(str(video_path))
                written.append(video_path)
        finally:
            if context is not None:
                await context.close()
            elif not page.is_closed():
                await page.close()
        await browser.close()
    return written


def render_targets(run_id: str, video: bool = False, runs_root: Path = Path("runs")) -> list[RenderTarget]:
    store = RunStore.open_existing(run_id, runs_root)
    shots = store.root / "screenshots"
    videos = store.root / "recordings"
    targets: list[RenderTarget] = []
    for row in store.rows():
        artifact = row.get("artifact_path")
        if not artifact:
            continue
        row_id = row["row_id"]
        targets.append(
            RenderTarget(
                html_path=Path(artifact),
                screenshot_path=shots / f"{row_id}.png",
                video_path=videos / f"{row_id}.webm" if video else None,
            )
        )
    return targets


async def render_run_async(
    run_id: str,
    video: bool = False,
    width: int = 1280,
    height: int = 720,
    record_seconds: float = 3.0,
    runs_root: Path = Path("runs"),
) -> list[Path]:
    out: list[Path] = []
    for target in render_targets(run_id, video=video, runs_root=runs_root):
        target.screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        out.extend(
            await render_html_file(
                target.html_path,
                target.screenshot_path,
                width=width,
                height=height,
                video_path=target.video_path,
                record_seconds=record_seconds,
            )
        )
    return out


def render_run(
    run_id: str,
    video: bool = False,
    width: int = 1280,
    height: int = 720,
    record_seconds: float = 3.0,
    runs_root: Path = Path("runs"),
) -> list[Path]:
    return asyncio.run(
        render_run_async(
            run_id,
            video=video,
            width=width,
            height=height,
            record_seconds=record_seconds,
            runs_root=runs_root,
        )
    )
