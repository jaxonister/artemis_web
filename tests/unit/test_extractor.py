"""DOM 元素提取单元测试。"""

from pathlib import Path

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.perception.extractor import DomExtractor, assign_refs

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_extract_visible_interactive_elements() -> None:
    """应提取可见可交互元素，并排除隐藏元素。"""
    driver = PlaywrightDriver(engine="chromium", headless=True, timeout_ms=5000)
    await driver.launch()
    try:
        await driver.page.goto((FIXTURES / "index.html").as_uri())
        elements = await DomExtractor().extract(driver.page)
        names = {element.name for element in elements}
        assert "搜索" in names
        assert "登录" in names
        assert "隐藏按钮" not in names
        assert all(element.css_path for element in elements)
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_extract_shadow_dom_button() -> None:
    """应穿透 Shadow DOM 提取按钮。"""
    driver = PlaywrightDriver(engine="chromium", headless=True, timeout_ms=5000)
    await driver.launch()
    try:
        await driver.page.goto((FIXTURES / "shadow.html").as_uri())
        elements = await DomExtractor().extract(driver.page)
        assert "影子按钮" in {element.name for element in elements}
    finally:
        await driver.close()


def test_assign_refs_is_sequential() -> None:
    """过滤后的 ref 应从 e1 开始连续分配。"""
    result = assign_refs(
        [ElementDescriptor(ref=""), ElementDescriptor(ref="")]
    )
    assert [element.ref for element in result] == ["e1", "e2"]


@pytest.mark.asyncio
async def test_extract_draggable_element(driver) -> None:
    """应把 draggable=true 的元素作为交互元素提取。"""
    await driver.page.set_content(
        '<div id="draggable" draggable="true">Drag Me</div>'
        '<div id="drop">Drop Here</div>'
    )
    elements = await DomExtractor().extract(driver.page)
    target = next(
        element for element in elements if element.name == "Drag Me"
    )
    assert target.is_draggable is True


@pytest.mark.asyncio
async def test_extract_unlabeled_inputs_use_placeholder_or_name_id(
    driver,
) -> None:
    """无标签输入框应回退 placeholder/title → name/id，已有 label 不覆盖。"""
    await driver.page.set_content(
        '<label for="named">姓名</label>'
        '<input id="named" name="full_name" placeholder="占位名">'
        '<input id="total_amt" type="text">'
        '<input name="phone_pro_input" type="text">'
    )
    elements = await DomExtractor().extract(driver.page)
    by_css = {element.css_path: element for element in elements}
    assert by_css["#named"].name == "姓名"
    assert by_css["#total_amt"].name == "total_amt"
    assert any(
        element.tag == "input"
        and element.name == "phone_pro_input"
        for element in elements
    )
