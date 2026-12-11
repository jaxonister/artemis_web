"""Playwright 驱动集成测试。"""

import asyncio

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver


@pytest.mark.asyncio
async def test_driver_navigates_and_snapshots() -> None:
    """驱动应能启动、导航并返回页面快照。"""
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        await driver.navigate(
            "data:text/html,<title>Demo</title><button>Go</button>"
        )
        snapshot = await driver.snapshot(screenshot=False)
        assert snapshot.title == "Demo"
        assert "data:text/html" in snapshot.url
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_new_page_event_switches_active_page(driver) -> None:
    """新标签页加载完成后应自动切换到该页。"""
    new_page = await driver.context.new_page()
    await new_page.set_content("<title>Popup</title><h1>popup</h1>")
    for _ in range(50):
        if driver.page is new_page:
            break
        await asyncio.sleep(0.1)
    assert driver.page is new_page
    assert await driver.page.title() == "Popup"


@pytest.mark.asyncio
async def test_dialog_is_accepted_and_recorded(driver) -> None:
    """弹窗应默认接受并记录消息。"""
    await asyncio.wait_for(
        driver.page.evaluate("alert('hi')"),
        timeout=5,
    )
    assert "hi" in driver.dialog_messages


@pytest.mark.asyncio
async def test_trace_mode_off_disables_tracing(driver, monkeypatch) -> None:
    """trace 模式为 off 时不启动录制。"""
    monkeypatch.setattr(settings, "ARTEMIS_WEB_TRACE_MODE", "off")
    await driver.start_trace()
    assert driver._is_tracing is False


@pytest.mark.asyncio
async def test_trace_mode_actions_starts_tracing(driver, monkeypatch) -> None:
    """trace 模式为 actions 时启动轻量录制。"""
    monkeypatch.setattr(settings, "ARTEMIS_WEB_TRACE_MODE", "actions")
    await driver.start_trace()
    try:
        assert driver._is_tracing is True
    finally:
        await driver.stop_trace()
