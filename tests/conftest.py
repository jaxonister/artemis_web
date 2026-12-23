"""pytest 共享 fixture。"""

from collections.abc import AsyncIterator

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.llm.fake import FakeLLMClient


@pytest.fixture(autouse=True)
def _disable_custom_js_by_default(monkeypatch) -> None:
    """默认关闭自定义 JS，避免本地 ``.env`` 影响用例结果。

    需要自定义 JS 的用例在测试体内自行 monkeypatch 打开。
    """
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_ENABLED",
        False,
    )


@pytest.fixture(autouse=True)
def _disable_finish_check_and_force_exit(monkeypatch) -> None:
    """默认关闭完成校验与 CLI 强制退出，避免影响既有用例。

    完成校验/强制退出的专项用例在测试体内自行打开。
    """
    monkeypatch.setattr(settings, "ARTEMIS_WEB_FINISH_CHECK", False)
    monkeypatch.setattr(settings, "ARTEMIS_WEB_CLI_FORCE_EXIT", False)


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
