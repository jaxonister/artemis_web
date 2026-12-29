"""遮挡开关/复选框点击兜底集成测试。"""

import time

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor
from artemis_web.constants import ErrorType
from artemis_web.perception.extractor import DomExtractor


@pytest.mark.asyncio
async def test_extractor_exposes_control_label_without_inner_spans(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """label 内嵌 checkbox/switch 时优先暴露 label，不暴露内部装饰 span。"""
    await driver.page.goto(
        f"{local_http_server}/covered_switch.html"
    )
    elements = await DomExtractor().extract(driver.page)
    edit = next(
        element
        for element in elements
        if element.name == "Edit mode"
    )
    assert "label" in edit.css_path
    assert not any(
        element.css_path == "#edit-mode-track"
        for element in elements
    )


@pytest.mark.asyncio
async def test_click_covered_switch_falls_back_to_label(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """被遮挡的 switch 应通过最近 label 兜底成功切换且不超时。"""
    await driver.page.goto(
        f"{local_http_server}/covered_switch.html"
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="switch",
        name="Covered switch",
        tag="span",
        css_path="#covered-track",
    )
    started = time.monotonic()
    await driver.click(descriptor)
    elapsed = time.monotonic() - started
    assert elapsed < 2.0
    assert await driver.page.evaluate("window.__coveredToggled") is True
    assert await driver.page.locator("#covered-toggle").is_checked()


@pytest.mark.asyncio
async def test_covered_click_second_time_gives_suggestions(
    driver: PlaywrightDriver,
) -> None:
    """同一目标连续 covered 时错误信息应给出更多替代建议。"""
    await driver.page.set_content(
        "<button id='btn'>按钮</button>"
        "<div id='mask' style='position:fixed;inset:0;z-index:9'></div>"
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="按钮",
        tag="button",
        css_path="#btn",
    )
    for attempt in range(2):
        with pytest.raises(ActionError) as exc_info:
            await driver.click(descriptor)
        assert exc_info.value.error_type == ErrorType.COVERED
        message = exc_info.value.message
        if attempt == 1:
            assert "force=true" in message
            assert "click_xy" in message
