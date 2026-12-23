"""驱动关闭流程单元测试。"""

import asyncio
import json
import time
from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver


class FakePage:
    """上下文关闭后读取 URL 会失败的假页面。"""

    def __init__(self) -> None:
        self.closed = False

    @property
    def url(self) -> str:
        if self.closed:
            raise RuntimeError("页面已关闭")
        return "https://example.com/page"


class FakeContext:
    """关闭时标记页面已关闭。"""

    def __init__(self, page: FakePage) -> None:
        self.page = page
        self.closed = False

    async def close(self) -> None:
        self.closed = True
        self.page.closed = True


class FakeVideo:
    """要求上下文先关闭才能读取路径。"""

    def __init__(self, context: FakeContext, path: Path) -> None:
        self.context = context
        self.path_value = path
        self.called = False

    async def path(self) -> Path:
        assert self.context.closed, "必须先关闭上下文"
        self.called = True
        return self.path_value


class FakeBrowser:
    """记录关闭调用。"""

    def __init__(self) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class FakePlaywright:
    """记录停止调用。"""

    def __init__(self) -> None:
        self.stopped = False

    async def stop(self) -> None:
        self.stopped = True


class SlowContext:
    """关闭时会长时间阻塞的假上下文。"""

    async def close(self) -> None:
        await asyncio.sleep(10)


@pytest.mark.asyncio
async def test_close_context_before_reading_video(tmp_path) -> None:
    """应先关闭上下文，再读取录屏路径并写入清单。"""
    page = FakePage()
    context = FakeContext(page)
    video_dir = tmp_path / "video"
    video_dir.mkdir()
    video_file = video_dir / "page.webm"
    video_file.write_bytes(b"video")
    video = FakeVideo(context, video_file)
    browser = FakeBrowser()
    playwright = FakePlaywright()

    driver = PlaywrightDriver()
    driver._page = page
    driver._context = context
    driver._browser = browser
    driver._playwright = playwright
    driver._page_videos = [(page, video)]
    driver._video_dir = video_dir

    await driver.close()

    assert video.called is True
    manifest = json.loads(
        (tmp_path / "videos.json").read_text(encoding="utf-8")
    )
    assert manifest["videos"][0]["url"] == "https://example.com/page"
    assert manifest["videos"][0]["is_active"] is True
    assert browser.closed is True
    assert playwright.stopped is True


@pytest.mark.asyncio
async def test_close_step_timeout_does_not_hang(monkeypatch) -> None:
    """关闭步骤超时后应继续完成其余清理，而不是一直等待。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS",
        0.05,
    )
    browser = FakeBrowser()
    playwright = FakePlaywright()
    driver = PlaywrightDriver()
    driver._context = SlowContext()  # type: ignore[assignment]
    driver._browser = browser  # type: ignore[assignment]
    driver._playwright = playwright  # type: ignore[assignment]

    started = time.monotonic()
    await driver.close()
    elapsed = time.monotonic() - started

    assert elapsed < 1.0
    assert browser.closed is True
    assert playwright.stopped is True
