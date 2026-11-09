"""元素提取优先级、弹窗遮挡与配额测试。"""

from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor
from artemis_web.llm.prompts import format_elements
from artemis_web.perception.extractor import (
    DomExtractor,
    is_interactive_element,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_interactive_first_includes_late_modal(driver_page) -> None:
    """交互元素优先，末尾弹窗的输入框不能被文本元素挤掉。"""
    await driver_page.goto((FIXTURES / "long_modal.html").as_uri())
    await driver_page.wait_for_timeout(200)
    elements = await DomExtractor(
        max_interactive_elements=10,
        max_text_elements=5,
    ).extract(driver_page)
    names = {element.name for element in elements}
    assert "电子邮件/用户名" in names
    assert "密码" in names
    modal_inputs = [
        element
        for element in elements
        if element.name in {"电子邮件/用户名", "密码"}
    ]
    assert modal_inputs
    assert all(
        element.container.startswith("dialog:")
        for element in modal_inputs
    )
    assert sum(
        1 for element in elements
        if is_interactive_element(element)
    ) <= 10
    assert sum(
        1 for element in elements
        if not is_interactive_element(element)
    ) <= 5


@pytest.mark.asyncio
async def test_quota_is_configurable(driver_page) -> None:
    """交互/文本配额应可分别配置。"""
    await driver_page.set_content(
        "<button>A</button><button>B</button><button>C</button>"
        "<p>P1</p><p>P2</p><p>P3</p>"
    )
    elements = await DomExtractor(
        max_interactive_elements=2,
        max_text_elements=1,
    ).extract(driver_page)
    assert len(
        [element for element in elements if element.tag == "button"]
    ) == 2
    assert len(
        [element for element in elements if element.tag == "p"]
    ) == 1
    assert len(elements) == 3


@pytest.mark.asyncio
async def test_modal_covers_background_click(driver_page) -> None:
    """弹窗遮挡背景按钮时应快速返回 covered，弹窗内按钮可点击。"""
    await driver_page.goto((FIXTURES / "modal_cover.html").as_uri())
    elements = await DomExtractor().extract(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)
    background = next(
        element for element in elements if element.name == "背景按钮"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.click(background)
    assert exc_info.value.error_type == ErrorType.COVERED
    assert "弹窗" in exc_info.value.message

    modal_button = next(
        element for element in elements if element.name == "弹窗按钮"
    )
    await driver.click(modal_button)
    assert await driver_page.evaluate("window.__modal") == 1


@pytest.mark.asyncio
async def test_snapshot_reports_caps_and_truncation(
    driver_page,
    monkeypatch,
) -> None:
    """快照应报告配额、截断标记与弹窗输入框。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS",
        10,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_MAX_TEXT_ELEMENTS",
        5,
    )
    await driver_page.goto((FIXTURES / "long_modal.html").as_uri())
    await driver_page.wait_for_timeout(200)
    driver = PlaywrightDriver.from_page(driver_page)
    snapshot = await driver.snapshot()
    assert snapshot.truncated_by_cap is True
    assert snapshot.cap_interactive == 10
    assert snapshot.cap_text == 5
    names = {element.name for element in snapshot.elements}
    assert "电子邮件/用户名" in names
    assert "密码" in names


def test_format_elements_shows_dialog_context() -> None:
    """元素文本应展示弹窗上下文。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="button",
                name="登录",
                container="dialog: 欢迎回来",
            )
        ]
    )
    assert "(dialog: 欢迎回来)" in text
