"""定位解析与元素动作集成测试。"""

from pathlib import Path

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor
from artemis_web.perception.extractor import DomExtractor
from artemis_web.perception.locators import LocatorResolver

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_resolve_by_role_name(driver_page) -> None:
    """应能通过 role + name 定位唯一元素。"""
    await driver_page.set_content('<button aria-label="提交">提交</button>')
    elements = await DomExtractor().extract(driver_page)
    resolved = await LocatorResolver(driver_page).resolve(elements[0])
    assert resolved.strategy in {
        "test_id",
        "role_exact",
        "role_partial",
        "label",
        "placeholder",
        "text",
        "css",
    }
    assert resolved.count == 1


@pytest.mark.asyncio
async def test_multiple_matches_disambiguated_by_css(driver_page) -> None:
    """同名多命中时应使用该元素的唯一 CSS 路径消歧。"""
    await driver_page.set_content(
        '<button onclick="document.title=\'first\'">确定</button>'
        '<button onclick="document.title=\'second\'">确定</button>'
    )
    elements = await DomExtractor().extract(driver_page)
    resolved = await LocatorResolver(driver_page).resolve(elements[0])
    assert resolved.strategy == "css_disambiguated"
    await resolved.locator.click()
    assert await driver_page.title() == "first"


@pytest.mark.asyncio
async def test_multiple_matches_without_unique_css_are_rejected(
    driver_page,
) -> None:
    """CSS 路径也无法唯一确定时必须拒绝歧义。"""
    await driver_page.set_content("<button>确定</button><button>确定</button>")
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="确定",
        css_path="button",
    )
    with pytest.raises(ActionError) as exc_info:
        await LocatorResolver(driver_page).resolve(descriptor)
    assert exc_info.value.error_type == ErrorType.AMBIGUOUS


@pytest.mark.asyncio
async def test_duplicate_inputs_disambiguated_by_css_and_placeholder(
    driver_page,
) -> None:
    """两个可见、同名的密码/文本框应通过 CSS 路径与占位符消歧。"""
    await driver_page.set_content(
        '<div style="position:relative;width:240px;height:40px">'
        '<input id="pwd" type="password" placeholder="输入密码" '
        'style="position:absolute;inset:0">'
        '<input id="pwdtext" type="text" placeholder="输入密码" '
        'style="position:absolute;inset:0">'
        "</div>"
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="textbox",
        name="输入密码",
        css_path="#pwd",
    )
    resolved = await LocatorResolver(driver_page).resolve(descriptor)
    assert resolved.strategy == "css_disambiguated"
    await resolved.locator.fill("secret")
    assert await driver_page.input_value("#pwd") == "secret"
    assert await driver_page.input_value("#pwdtext") == ""


@pytest.mark.asyncio
async def test_fill_range_input_sets_value(driver_page) -> None:
    """fill 应能直接设置 range 滑块数值并触发 input/change。"""
    await driver_page.set_content(
        '<input type="range" min="0" max="100" value="0" '
        'aria-label="滑块" oninput="document.title=this.value">'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="slider",
        name="滑块",
        css_path="input",
    )
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.fill(descriptor, "50")
    assert await driver_page.input_value("input") == "50"
    assert await driver_page.title() == "50"


@pytest.mark.asyncio
async def test_iframe_element_resolved_in_its_frame(driver_page) -> None:
    """iframe 内元素必须在所属 frame 内解析，不能点到主页面同名元素。"""
    await driver_page.goto((FIXTURES / "iframe.html").as_uri())
    await driver_page.wait_for_timeout(300)
    elements = await DomExtractor().extract(driver_page)
    target = next(
        element for element in elements if element.name == "框架内按钮"
    )
    resolved = await LocatorResolver(driver_page).resolve(target)
    await resolved.locator.click()
    assert await driver_page.frames[1].title() == "child"
    assert await driver_page.title() != "main"


@pytest.mark.asyncio
async def test_removed_element_does_not_fall_back_to_coordinates(
    driver_page,
) -> None:
    """普通元素定位失败时必须报错，不能静默点坐标。"""
    await driver_page.set_content(
        '<button onclick="document.title=\'clicked\'">提交</button>'
    )
    elements = await DomExtractor().extract(driver_page)
    target = elements[0]
    await driver_page.evaluate("document.querySelector('button').remove()")
    driver = PlaywrightDriver.from_page(driver_page)
    with pytest.raises(ActionError) as exc_info:
        await driver.click(target)
    assert exc_info.value.error_type == ErrorType.NOT_FOUND


@pytest.mark.asyncio
async def test_canvas_coordinate_fallback_validates_hit(driver_page) -> None:
    """canvas 允许坐标兜底，但目标消失时命中校验必须失败。"""
    await driver_page.set_content(
        '<canvas width="120" height="60" '
        'onclick="document.title=\'canvas\'"></canvas>'
    )
    elements = await DomExtractor().extract(driver_page)
    canvas = next(element for element in elements if element.tag == "canvas")
    assert canvas.allows_coordinate_fallback is True

    driver = PlaywrightDriver.from_page(driver_page)
    await driver.click(canvas)
    assert await driver_page.title() == "canvas"

    await driver_page.set_content("")
    with pytest.raises(ActionError) as exc_info:
        await driver.click(canvas)
    assert exc_info.value.error_type == ErrorType.NOT_FOUND


@pytest.mark.asyncio
async def test_fill_does_not_use_coordinates(driver_page) -> None:
    """填写动作永不使用坐标兜底。"""
    await driver_page.set_content('<input aria-label="姓名">')
    elements = await DomExtractor().extract(driver_page)
    target = elements[0]
    await driver_page.evaluate("document.querySelector('input').remove()")
    driver = PlaywrightDriver.from_page(driver_page)
    with pytest.raises(ActionError) as exc_info:
        await driver.fill(target, "x")
    assert exc_info.value.error_type == ErrorType.NOT_FOUND


@pytest.mark.asyncio
async def test_click_and_fill_actions(driver_page) -> None:
    """驱动应能执行点击与填写。"""
    await driver_page.set_content(
        '<input id="name" aria-label="姓名">'
        '<button onclick="document.title=\'clicked\'">提交</button>'
    )
    elements = await DomExtractor().extract(driver_page)
    by_name = {element.name: element for element in elements}
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.fill(by_name["姓名"], "张三")
    assert await driver_page.input_value("#name") == "张三"
    await driver.click(by_name["提交"])
    assert await driver_page.title() == "clicked"
