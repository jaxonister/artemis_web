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

    def __init__(self, *, url: str = "https://example.com/page") -> None:
        self.url_value = url
        self.closed = False

    @property
    def url(self) -> str:
        if self.closed:
            raise RuntimeError("页面已关闭")
        return self.url_value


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


class SlowCloseContext(FakeContext):
    """关闭时会长时间阻塞的假上下文，保留页面状态供断言。"""

    async def close(self) -> None:
        await asyncio.sleep(10)


class RecordingLogger:
    """记录 warning 的假 logger。"""

    def __init__(self) -> None:
        self.warnings: list[str] = []

    def warning(self, message: str, *args, **kwargs) -> None:
        self.warnings.append(
            message.format(*args) if args else str(message)
        )

    def debug(self, *args, **kwargs) -> None:
        return None

    def info(self, *args, **kwargs) -> None:
        return None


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


@pytest.mark.asyncio
async def test_empty_video_file_skipped_and_warned(
    tmp_path,
    monkeypatch,
) -> None:
    """空录屏文件不写入可播放清单，并记录 warning。"""
    recorder = RecordingLogger()
    monkeypatch.setattr(
        "artemis_web.drivers.playwright_driver.logger",
        recorder,
    )
    empty_page = FakePage(url="https://example.com/empty")
    valid_page = FakePage(url="https://example.com/valid")
    context = FakeContext(empty_page)
    video_dir = tmp_path / "video"
    video_dir.mkdir()
    empty_file = video_dir / "empty.webm"
    empty_file.write_bytes(b"")
    valid_file = video_dir / "valid.webm"
    valid_file.write_bytes(b"video")
    empty_video = FakeVideo(context, empty_file)
    valid_video = FakeVideo(context, valid_file)
    browser = FakeBrowser()
    playwright = FakePlaywright()

    driver = PlaywrightDriver()
    driver._page = valid_page
    driver._context = context
    driver._browser = browser
    driver._playwright = playwright
    driver._page_videos = [
        (empty_page, empty_video),
        (valid_page, valid_video),
    ]
    driver._video_dir = video_dir

    await driver.close()

    manifest = json.loads(
        (tmp_path / "videos.json").read_text(encoding="utf-8")
    )
    assert len(manifest["videos"]) == 1
    assert manifest["videos"][0]["file"] == "video/valid.webm"
    assert manifest["videos"][0]["url"] == "https://example.com/valid"
    assert manifest["videos"][0]["is_active"] is True
    assert any("缺失或为空" in item for item in recorder.warnings)


@pytest.mark.asyncio
async def test_missing_video_file_does_not_write_manifest(
    tmp_path,
    monkeypatch,
) -> None:
    """录屏文件缺失时不写入清单并记录 warning。"""
    recorder = RecordingLogger()
    monkeypatch.setattr(
        "artemis_web.drivers.playwright_driver.logger",
        recorder,
    )
    page = FakePage()
    context = FakeContext(page)
    video_dir = tmp_path / "video"
    video_dir.mkdir()
    missing_video = FakeVideo(context, video_dir / "missing.webm")
    browser = FakeBrowser()
    playwright = FakePlaywright()

    driver = PlaywrightDriver()
    driver._page = page
    driver._context = context
    driver._browser = browser
    driver._playwright = playwright
    driver._page_videos = [(page, missing_video)]
    driver._video_dir = video_dir

    await driver.close()

    assert not (tmp_path / "videos.json").exists()
    assert any("缺失或为空" in item for item in recorder.warnings)


@pytest.mark.asyncio
async def test_context_close_timeout_skips_manifest_with_warning(
    tmp_path,
    monkeypatch,
) -> None:
    """上下文关闭超时时记录 warning，不写入可能半成品的录屏清单。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS",
        0.05,
    )
    recorder = RecordingLogger()
    monkeypatch.setattr(
        "artemis_web.drivers.playwright_driver.logger",
        recorder,
    )
    page = FakePage()
    context = SlowCloseContext(page)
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

    assert not (tmp_path / "videos.json").exists()
    assert video.called is False
    assert any("未正常关闭" in item for item in recorder.warnings)
    assert browser.closed is True
    assert playwright.stopped is True
