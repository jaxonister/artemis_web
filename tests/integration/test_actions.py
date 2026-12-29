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
        "css_disambiguated",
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
    assert "role_exact 命中 2 个" in exc_info.value.message


@pytest.mark.asyncio
async def test_unique_candidate_must_match_snapshot_xpath(
    driver,
    local_http_server: str,
) -> None:
    """唯一命中但与快照 xpath 不一致的候选应丢弃并继续后续策略。"""
    await driver.page.goto(f"{local_http_server}/form_same_name.html")
    snapshot = await driver.snapshot()
    primary = next(
        element
        for element in snapshot.elements
        if element.tag == "input" and element.name == "field_a"
    )
    descriptor = primary.model_copy(
        update={
            "css_path": "",
            "xpath": "//input[@name='field_a']",
        }
    )
    partial = driver.page.get_by_role(
        "textbox",
        name="field_a",
        exact=False,
    )
    assert await partial.count() == 1
    assert await partial.first.get_attribute("id") == "secondary"

    resolved = await LocatorResolver(driver.page).resolve(descriptor)
    assert resolved.strategy == "xpath"
    assert await resolved.locator.evaluate(
        "el => el.getAttribute('name')"
    ) == "field_a"

    await driver.click(descriptor)
    assert await driver.page.evaluate("document.activeElement.id") == (
        "primary"
    )
    await driver.fill(descriptor, "仅第一个")
    assert await driver.page.input_value("#primary") == "仅第一个"
    assert await driver.page.input_value("#secondary") == ""
    assert (
        await driver.read(kind="value", element=descriptor) == "仅第一个"
    )
    assert (
        await driver.read(
            kind="attribute",
            element=descriptor,
            attribute="name",
        )
        == "field_a"
    )


@pytest.mark.asyncio
async def test_same_name_buttons_use_snapshot_xpath_and_css_first(
    driver,
) -> None:
    """多个同名按钮时应优先用描述符 xpath/css 分别命中正确按钮。"""
    await driver.page.set_content(
        '<button onclick="window.__clicked=\'first\'">Add</button>'
        '<button onclick="window.__clicked=\'second\'">Add</button>'
        '<button id="css-second" '
        'onclick="window.__clicked=\'css-second\'">Add</button>'
    )

    async def click_and_read(descriptor: ElementDescriptor) -> str:
        await driver.page.evaluate("window.__clicked = ''")
        resolved = await LocatorResolver(driver.page).resolve(descriptor)
        await resolved.locator.click()
        return str(await driver.page.evaluate("window.__clicked"))

    first = ElementDescriptor(
        ref="e1",
        role="button",
        name="Add",
        tag="button",
        text="Add",
        xpath="/html/body/button[1]",
    )
    second = ElementDescriptor(
        ref="e2",
        role="button",
        name="Add",
        tag="button",
        text="Add",
        xpath="/html/body/button[2]",
    )
    css_third = ElementDescriptor(
        ref="e3",
        role="button",
        name="Add",
        tag="button",
        text="Add",
        css_path="#css-second",
    )
    assert await click_and_read(first) == "first"
    assert await click_and_read(second) == "second"
    assert await click_and_read(css_third) == "css-second"


@pytest.mark.asyncio
async def test_invalid_snapshot_path_falls_back_to_original_error(
    driver,
) -> None:
    """快照路径失效时应继续原有策略并返回原有错误。"""
    await driver.page.set_content(
        '<button onclick="window.__clicked=\'first\'">Add</button>'
        '<button onclick="window.__clicked=\'second\'">Add</button>'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="Add",
        tag="button",
        text="Add",
        css_path="#missing-button",
        xpath="//button[@id='missing-button']",
    )
    with pytest.raises(ActionError) as exc_info:
        await LocatorResolver(driver.page).resolve(descriptor)
    assert exc_info.value.error_type in {
        ErrorType.NOT_FOUND,
        ErrorType.AMBIGUOUS,
    }
    assert await driver.page.evaluate("window.__clicked || ''") == ""


@pytest.mark.asyncio
async def test_descriptor_without_paths_keeps_original_strategy(driver) -> None:
    """无 xpath/css 描述符保持原有定位策略与多命中歧义错误。"""
    await driver.page.set_content(
        '<button onclick="window.__clicked=\'only\'">Unique</button>'
    )
    unique = ElementDescriptor(
        ref="e1",
        role="button",
        name="Unique",
        tag="button",
        text="Unique",
    )
    resolved = await LocatorResolver(driver.page).resolve(unique)
    assert resolved.strategy == "role_exact"

    await driver.page.set_content(
        '<button onclick="window.__clicked=\'a\'">Dup</button>'
        '<button onclick="window.__clicked=\'b\'">Dup</button>'
    )
    duplicate = ElementDescriptor(
        ref="e2",
        role="button",
        name="Dup",
        tag="button",
        text="Dup",
    )
    with pytest.raises(ActionError) as exc_info:
        await LocatorResolver(driver.page).resolve(duplicate)
    assert exc_info.value.error_type is ErrorType.AMBIGUOUS
    assert "role_exact 命中 2 个" in exc_info.value.message


@pytest.mark.asyncio
async def test_duplicate_labeled_fields_disambiguated_by_xpath(
    driver_page,
) -> None:
    """SuiteCRM 风格的同名地址字段应通过唯一 xpath 消歧并命中正确字段。"""
    await driver_page.set_content(
        '<div class="shipping"><table><tbody>'
        '<tr><td><label for="shipping-street">Street:</label></td>'
        '<td><textarea id="shipping-street"></textarea></td></tr>'
        '<tr><td><label for="shipping-city">City:</label></td>'
        '<td><input id="shipping-city" type="text"></td></tr>'
        "</tbody></table></div>"
        '<div class="billing"><table><tbody>'
        '<tr><td><label for="billing-street">Street:</label></td>'
        '<td><textarea id="billing-street"></textarea></td></tr>'
        '<tr><td><label for="billing-city">City:</label></td>'
        '<td><input id="billing-city" type="text"></td></tr>'
        "</tbody></table></div>"
    )
    billing_street = ElementDescriptor(
        ref="e302",
        role="textbox",
        name="Street:",
        tag="textarea",
        type="textarea",
        label="Street:",
        xpath="//textarea[@id='billing-street']",
    )
    billing_city = ElementDescriptor(
        ref="e303",
        role="textbox",
        name="City:",
        tag="input",
        type="text",
        label="City:",
        xpath="//input[@id='billing-city']",
    )
    driver = PlaywrightDriver.from_page(driver_page)
    resolved = await LocatorResolver(driver_page).resolve(billing_street)
    assert resolved.strategy in {"css_disambiguated", "xpath"}
    await driver.fill(billing_street, "100 Billing Ave")
    await driver.fill(billing_city, "Metropolis")

    assert (
        await driver.read(kind="value", element=billing_street)
        == "100 Billing Ave"
    )
    assert await driver_page.input_value("#shipping-street") == ""
    assert await driver_page.input_value("#billing-street") == "100 Billing Ave"
    await driver_page.focus("#shipping-street")
    await driver.click(billing_street)
    assert await driver_page.evaluate("document.activeElement.id") == (
        "billing-street"
    )
    assert (
        await driver.read(kind="value", element=billing_city) == "Metropolis"
    )
    assert await driver_page.input_value("#shipping-city") == ""
    assert await driver_page.input_value("#billing-city") == "Metropolis"


@pytest.mark.asyncio
async def test_form_control_name_matches_external_label_and_descriptor_label(
    driver_page,
) -> None:
    """表单控件的名称校验应识别外部 label 与描述符 label 回退。"""
    await driver_page.set_content(
        '<label for="street">Street:</label>'
        '<textarea id="street"></textarea>'
        '<input id="city" type="text" aria-label="City:">'
        '<textarea id="notes"></textarea>'
    )
    resolver = LocatorResolver(driver_page)
    labeled = ElementDescriptor(
        ref="e1",
        role="textbox",
        name="Street:",
        tag="textarea",
        type="textarea",
    )
    assert await resolver._matches_name(
        driver_page.locator("#street"),
        labeled,
    )
    aria_labeled = ElementDescriptor(
        ref="e2",
        role="textbox",
        name="City:",
        tag="input",
        type="text",
    )
    assert await resolver._matches_name(
        driver_page.locator("#city"),
        aria_labeled,
    )
    descriptor_labeled = ElementDescriptor(
        ref="e3",
        role="textbox",
        name="备注",
        tag="textarea",
        type="textarea",
        label="备注",
    )
    assert await resolver._matches_name(
        driver_page.locator("#notes"),
        descriptor_labeled,
    )
    mismatched = ElementDescriptor(
        ref="e4",
        role="textbox",
        name="备注",
        tag="textarea",
        type="textarea",
        label="其他",
    )
    assert not await resolver._matches_name(
        driver_page.locator("#notes"),
        mismatched,
    )


@pytest.mark.asyncio
async def test_xpath_tag_mismatch_does_not_disambiguate(driver_page) -> None:
    """唯一 xpath 指向其他 tag 时不得用于消歧。"""
    await driver_page.set_content(
        "<button>确定</button><button>确定</button>"
        '<span id="wrong">确定</span>'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="button",
        name="确定",
        tag="button",
        xpath="//span[@id='wrong']",
    )
    with pytest.raises(ActionError) as exc_info:
        await LocatorResolver(driver_page).resolve(descriptor)
    assert exc_info.value.error_type == ErrorType.AMBIGUOUS
    assert "role_exact 命中 2 个" in exc_info.value.message


@pytest.mark.asyncio
async def test_duplicate_labeled_fields_without_xpath_are_ambiguous(
    driver_page,
) -> None:
    """两个同名字段缺少唯一 css/xpath 时仍应报歧义。"""
    await driver_page.set_content(
        '<label for="shipping-street">Street:</label>'
        '<textarea id="shipping-street"></textarea>'
        '<label for="billing-street">Street:</label>'
        '<textarea id="billing-street"></textarea>'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="textbox",
        name="Street:",
        tag="textarea",
        type="textarea",
        label="Street:",
    )
    with pytest.raises(ActionError) as exc_info:
        await LocatorResolver(driver_page).resolve(descriptor)
    assert exc_info.value.error_type == ErrorType.AMBIGUOUS
    assert "label 命中 2 个" in exc_info.value.message


@pytest.mark.asyncio
async def test_ambiguous_strategy_falls_through_to_next_strategy(
    driver_page,
) -> None:
    """某策略多命中且无法消歧时应继续尝试后续策略。"""
    await driver_page.set_content(
        '<input id="first" aria-label="备注" placeholder="唯一提示">'
        '<input id="second" aria-label="备注">'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="textbox",
        name="备注",
        tag="input",
        type="text",
        placeholder="唯一提示",
    )
    resolved = await LocatorResolver(driver_page).resolve(descriptor)
    assert resolved.strategy == "placeholder"
    assert resolved.count == 1
    await resolved.locator.fill("仅第一个")
    assert await driver_page.input_value("#first") == "仅第一个"
    assert await driver_page.input_value("#second") == ""


@pytest.mark.asyncio
async def test_visibility_filter_ignores_hidden_duplicate(driver_page) -> None:
    """同名候选中一个可见一个隐藏时应选中可见元素。"""
    await driver_page.set_content(
        '<label for="visible">备注</label>'
        '<input id="visible" type="text" aria-label="备注">'
        '<label for="hidden" style="display:none">备注</label>'
        '<input id="hidden" type="text" aria-label="备注" '
        'style="display:none">'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="textbox",
        name="",
        tag="input",
        type="text",
        label="备注",
    )
    resolved = await LocatorResolver(driver_page).resolve(descriptor)
    assert resolved.strategy == "label_visible"
    assert resolved.count == 1
    await resolved.locator.fill("可见值")
    assert await driver_page.input_value("#visible") == "可见值"
    assert await driver_page.input_value("#hidden") == ""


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
async def test_fill_range_input_respects_controlled_value_tracker(
    driver_page,
) -> None:
    """range 滑块应通过原生 setter 写入，使受控组件状态真正更新。"""
    await driver_page.goto((FIXTURES / "range_controlled.html").as_uri())
    descriptor = ElementDescriptor(
        ref="e1",
        role="slider",
        name="滑块",
        css_path="#slider",
    )
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.fill(descriptor, "95")
    assert await driver_page.input_value("#slider") == "95"
    assert await driver_page.text_content("#display") == "95"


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
