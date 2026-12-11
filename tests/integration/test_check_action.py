"""勾选动作对原生控件与自绘控件的兼容测试。"""

import pytest

from artemis_web.drivers.types import ElementDescriptor


@pytest.mark.asyncio
async def test_check_custom_control_toggles_by_click(driver) -> None:
    """自绘复选框应通过点击切换，并保持幂等。"""
    await driver.page.set_content(
        """
        <span class="icon-select" role="checkbox" aria-label="复选框"
              onclick="this.classList.toggle('selected')">□</span>
        """
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="复选框",
        tag="span",
        xpath="/html/body/span",
    )
    locator = driver.page.locator("span")

    await driver.check(element, checked=False)
    assert "selected" not in (await locator.get_attribute("class") or "")

    await driver.check(element, checked=True)
    assert "selected" in (await locator.get_attribute("class") or "")
    assert await driver.is_checked(element) is True

    await driver.check(element, checked=True)
    assert "selected" in (await locator.get_attribute("class") or "")

    await driver.check(element, checked=False)
    assert "selected" not in (await locator.get_attribute("class") or "")
    assert await driver.is_checked(element) is False


@pytest.mark.asyncio
async def test_check_native_input_uses_checked_state(driver) -> None:
    """原生复选框应直接设置 checked 状态。"""
    await driver.page.set_content(
        '<input type="checkbox" aria-label="记住我">'
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="记住我",
        tag="input",
        type="checkbox",
        xpath="/html/body/input",
    )
    locator = driver.page.locator("input")

    await driver.check(element, checked=True)
    assert await locator.is_checked()

    await driver.check(element, checked=False)
    assert not await locator.is_checked()
