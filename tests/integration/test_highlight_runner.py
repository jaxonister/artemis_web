"""执行器使用高亮截图与录屏清单的集成测试。"""

import asyncio
import json
from pathlib import Path
from urllib.parse import unquote

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.drivers.playwright_driver import PlaywrightDriver


@pytest.mark.asyncio
async def test_runner_uses_highlighted_screenshot(
    driver,
    fake_llm,
    monkeypatch,
) -> None:
    """带 ref 的动作应使用高亮截图并清除红框。"""
    await driver.page.set_content("<button>按钮</button>")
    calls: list[str] = []

    async def fake_highlight(element) -> None:
        calls.append("highlight")

    async def fake_capture() -> str:
        return "highlighted"

    async def fake_clear() -> None:
        calls.append("clear")

    monkeypatch.setattr(driver, "highlight_element", fake_highlight)
    monkeypatch.setattr(
        driver,
        "capture_screenshot_base64",
        fake_capture,
    )
    monkeypatch.setattr(driver, "clear_highlight", fake_clear)

    fake_llm.responses = [
        {"action": "click", "ref": "e1"},
        {"action": "finish", "status": "success", "summary": "ok"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    await runner.run(goal="点击")

    click_step = next(
        step
        for step in runner.transcript.steps
        if step.action.get("action") == "click"
    )
    assert click_step.screenshot_base64 == "highlighted"
    assert calls == ["highlight", "clear"]


@pytest.mark.asyncio
async def test_driver_writes_video_manifest(tmp_path: Path) -> None:
    """多标签页关闭后应写入带活动标记的录屏清单。"""
    video_dir = tmp_path / "playwright" / "video"
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
        video_dir=video_dir,
    )
    await driver.launch()
    try:
        await driver.navigate("data:text/html,<h1>旧页面</h1>")
        other = await driver.context.new_page()
        await other.goto("data:text/html,<h1>新页面</h1>")
        for _ in range(50):
            if driver.page is other:
                break
            await asyncio.sleep(0.1)
    finally:
        await driver.close()

    manifest = tmp_path / "playwright" / "videos.json"
    assert manifest.exists()
    entries = json.loads(manifest.read_text(encoding="utf-8"))["videos"]
    assert len(entries) == 2
    for entry in entries:
        video_path = manifest.parent / entry["file"]
        assert video_path.is_file(), entry["file"]
        content = video_path.read_bytes()
        assert len(content) > 0
        # WebM 以 EBML 头开始；截断在缓冲区边界的文件通常缺少收尾信息。
        assert content[:4] == b"\x1a\x45\xdf\xa3"
    active = [entry for entry in entries if entry["is_active"]]
    assert len(active) == 1
    assert "新页面" in unquote(active[0]["url"])
