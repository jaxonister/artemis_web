"""表单校验反馈集成测试。"""

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver


@pytest.mark.asyncio
async def test_invalid_submit_reports_field_validation_and_valid_submits(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """非法电话阻止提交并返回字段级校验提示，合法数据可提交成功。"""
    await driver.page.goto(
        f"{local_http_server}/form_validation.html"
    )
    snapshot = await driver.snapshot()
    add_button = next(
        element for element in snapshot.elements
        if element.name == "Add"
    )
    await driver.click(add_button)
    texts = [alert.text for alert in driver.last_alerts]
    assert any(
        "页面校验失败" in text and "phone_pro_input" in text
        for text in texts
    )
    assert await driver.page.evaluate(
        "window.__submitted || 0"
    ) == 0

    phone = next(
        element for element in snapshot.elements
        if element.name == "Phone"
    )
    await driver.fill(phone, "0100000000")
    await driver.click(add_button)
    assert await driver.page.evaluate("window.__submitted") == 1
    assert not any(
        "页面校验失败" in alert.text
        for alert in driver.last_alerts
    )
