"""页面提示与正文读取集成测试。"""

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver


@pytest.mark.asyncio
async def test_read_alerts(driver_page) -> None:
    """read(alerts) 应返回可见提示。"""
    await driver_page.set_content(
        '<div class="alert alert-error">用户名或密码错误</div>'
    )
    driver = PlaywrightDriver.from_page(driver_page)
    text = await driver.read(kind="alerts")
    assert "用户名或密码错误" in text


@pytest.mark.asyncio
async def test_read_page_text_without_ref(driver_page) -> None:
    """read(text) 不带 ref 时应返回页面正文。"""
    await driver_page.set_content("<p>页面正文内容</p>")
    driver = PlaywrightDriver.from_page(driver_page)
    text = await driver.read(kind="text")
    assert "页面正文内容" in text
