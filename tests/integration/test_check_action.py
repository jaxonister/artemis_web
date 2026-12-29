"""勾选动作对原生控件与自绘控件的兼容测试。"""

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.types import ActionError, ElementDescriptor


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


@pytest.mark.asyncio
async def test_check_label_role_reads_nested_input_state(driver) -> None:
    """label[role=checkbox] 应读取嵌套原生 input 的实时状态。"""
    await driver.page.set_content(
        """
        <label id="cb-label" role="checkbox" aria-label="同意">
          <input id="cb" type="checkbox" />
          同意
        </label>
        """
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="同意",
        tag="label",
        css_path="#cb-label",
    )
    await driver.check(element, checked=True)
    assert await driver.page.locator("#cb").is_checked()
    assert await driver.is_checked(element) is True

    # 外部改变原生控件状态后应实时反映，不回退快照旧值。
    await driver.page.locator("#cb").uncheck()
    stale = element.model_copy(update={"checked": True})
    assert await driver.is_checked(stale) is False

    await driver.check(element, checked=True)
    assert await driver.page.locator("#cb").is_checked()
    await driver.check(element, checked=False)
    assert not await driver.page.locator("#cb").is_checked()


@pytest.mark.asyncio
async def test_check_aria_checked_custom_control(driver) -> None:
    """aria-checked 自绘控件应实时读取并验证切换结果。"""
    await driver.page.set_content(
        """
        <div id="aria-cb" role="checkbox" aria-checked="false"
             aria-label="自绘复选框"
             onclick="this.setAttribute('aria-checked',
               this.getAttribute('aria-checked') === 'true'
                 ? 'false' : 'true')">
          □
        </div>
        """
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="自绘复选框",
        tag="div",
        css_path="#aria-cb",
    )
    await driver.check(element, checked=True)
    assert await driver.is_checked(element) is True
    assert (
        await driver.page.locator("#aria-cb").get_attribute("aria-checked")
        == "true"
    )

    await driver.check(element, checked=False)
    assert await driver.is_checked(element) is False
    assert (
        await driver.page.locator("#aria-cb").get_attribute("aria-checked")
        == "false"
    )


@pytest.mark.asyncio
async def test_check_label_for_associated_input(driver) -> None:
    """label[for] 关联的输入框状态应能被解析与切换。"""
    await driver.page.set_content(
        """
        <input id="accept" type="checkbox" />
        <label id="accept-label" for="accept" role="checkbox"
               aria-label="协议">同意协议</label>
        """
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="协议",
        tag="label",
        css_path="#accept-label",
    )
    await driver.check(element, checked=True)
    assert await driver.page.locator("#accept").is_checked()
    assert await driver.is_checked(element) is True

    await driver.check(element, checked=False)
    assert not await driver.page.locator("#accept").is_checked()
    assert await driver.is_checked(element) is False


@pytest.mark.asyncio
async def test_check_unreadable_decorative_element_raises(driver) -> None:
    """无状态装饰元素无法判定勾选状态时应明确报错，而非回退快照。"""
    await driver.page.set_content(
        "<span id='deco'>装饰文本</span>"
    )
    element = ElementDescriptor(
        ref="e1",
        name="装饰文本",
        tag="span",
        css_path="#deco",
        checked=True,
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.is_checked(element)
    assert exc_info.value.error_type == ErrorType.UNKNOWN
    assert "无法判断" in exc_info.value.message
    assert "勾选状态" in exc_info.value.message

    with pytest.raises(ActionError) as exc_info:
        await driver.check(element, checked=True)
    assert "勾选状态" in exc_info.value.message
    assert (
        "无法判断" in exc_info.value.message
        or "仍无法" in exc_info.value.message
    )


@pytest.mark.asyncio
async def test_check_mismatch_after_click_raises(driver) -> None:
    """点击成功但状态未按期望变化时应抛出明确错误。"""
    await driver.page.set_content(
        """
        <span id="stuck" role="checkbox" aria-checked="false"
              aria-label="无响应复选框">□</span>
        """
    )
    element = ElementDescriptor(
        ref="e1",
        role="checkbox",
        name="无响应复选框",
        tag="span",
        css_path="#stuck",
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.check(element, checked=True)
    message = exc_info.value.message
    assert "不符合预期" in message
    assert "期望 checked=true" in message
    assert "实际为 false" in message
