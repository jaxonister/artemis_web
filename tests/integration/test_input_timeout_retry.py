"""输入动作超时重试与 stale_ref 集成测试。"""

import time

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


@pytest.mark.asyncio
async def test_fill_retries_once_after_timeout_when_attached() -> None:
    """单次超时后元素仍 attached 时应短暂重试并成功。"""
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=3000,
        action_timeout_ms=150,
    )
    await driver.launch()
    try:
        await driver.page.set_content(
            "<input id='late' aria-label='动态输入' disabled>"
            "<script>setTimeout(() => {"
            "document.getElementById('late').disabled = false;"
            "}, 450);</script>"
        )
        descriptor = ElementDescriptor(
            ref="e1",
            role="textbox",
            name="动态输入",
            tag="input",
            css_path="#late",
        )
        started = time.monotonic()
        await driver.fill(descriptor, "hello")
        assert time.monotonic() - started < 2.0
        assert await driver.page.input_value("#late") == "hello"
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_fill_returns_stale_ref_when_element_detached() -> None:
    """元素被移除时应返回明确的 stale_ref 错误。"""
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=3000,
        action_timeout_ms=250,
    )
    await driver.launch()
    try:
        await driver.page.set_content(
            "<input id='gone' aria-label='将移除' disabled>"
            "<script>setTimeout(() => {"
            "const el = document.getElementById('gone');"
            "if (el) el.remove();"
            "}, 80);</script>"
        )
        descriptor = ElementDescriptor(
            ref="e1",
            role="textbox",
            name="将移除",
            tag="input",
            css_path="#gone",
        )
        with pytest.raises(ActionError) as exc_info:
            await driver.fill(descriptor, "value")
        assert exc_info.value.error_type == ErrorType.STALE_REF
        assert "stale_ref" in exc_info.value.message
    finally:
        await driver.close()


def test_classify_not_attached_as_stale_ref() -> None:
    """not attached 错误应归类为 stale_ref。"""
    assert (
        PlaywrightDriver._classify_error(
            "Element is not attached to the DOM"
        )
        is ErrorType.STALE_REF
    )
