"""操作元素红框标记测试。"""

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.types import BBox, ElementDescriptor


async def _element_for_button(driver) -> ElementDescriptor:
    await driver.page.set_content(
        "<button id='target'>目标按钮</button>"
    )
    box = await driver.page.locator("#target").bounding_box()
    assert box is not None
    return ElementDescriptor(
        ref="e1",
        role="button",
        name="目标按钮",
        tag="button",
        xpath="/html/body/button",
        bbox=BBox(
            x=box["x"],
            y=box["y"],
            width=box["width"],
            height=box["height"],
        ),
    )


@pytest.mark.asyncio
async def test_highlight_draws_and_clears_red_box(driver) -> None:
    """高亮应在页面上绘制红框，清除后移除。"""
    element = await _element_for_button(driver)
    await driver.highlight_element(element)
    assert (
        await driver.page.locator("#__artemis_web_highlight__").count()
        == 1
    )
    screenshot = await driver.capture_screenshot_base64()
    assert screenshot

    await driver.clear_highlight()
    assert (
        await driver.page.locator("#__artemis_web_highlight__").count()
        == 0
    )


@pytest.mark.asyncio
async def test_highlight_can_be_disabled(driver, monkeypatch) -> None:
    """关闭开关时不绘制红框。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_HIGHLIGHT_TARGET",
        False,
    )
    element = await _element_for_button(driver)
    await driver.highlight_element(element)
    assert (
        await driver.page.locator("#__artemis_web_highlight__").count()
        == 0
    )
