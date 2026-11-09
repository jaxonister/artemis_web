"""pytest 共享 fixture。"""

from collections.abc import AsyncIterator

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.llm.fake import FakeLLMClient


@pytest.fixture
async def driver(monkeypatch) -> AsyncIterator[PlaywrightDriver]:
    """启动无头 Chromium 驱动，测试结束后关闭。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS",
        200,
    )
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        yield driver
    finally:
        await driver.close()


@pytest.fixture
async def driver_page(driver: PlaywrightDriver):
    """返回驱动当前页面。"""
    return driver.page


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    """返回一个空的 Fake LLM 客户端。"""
    return FakeLLMClient()
