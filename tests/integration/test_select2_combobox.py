"""Select2/自定义下拉框动作与值读取集成测试。"""

import pytest

from artemis_web.constants import ErrorType
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor
from artemis_web.perception.extractor import DomExtractor


@pytest.mark.asyncio
async def test_select2_extractor_exposes_combobox_and_skips_decorative_span(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """Select2 应暴露 combobox 容器、名称与选中文本，不暴露装饰 span。"""
    await driver.page.goto(f"{local_http_server}/select2.html")
    elements = await DomExtractor().extract(driver.page)
    combo = next(
        element
        for element in elements
        if element.role == "combobox" and element.name == "国家"
    )
    assert combo.tag == "span"
    assert combo.value == "请选择"
    assert not any(
        element.css_path == "#country-rendered"
        for element in elements
    )


@pytest.mark.asyncio
async def test_choose_select2_by_text_and_read_value(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """选择 Select2 选项应支持忽略大小写包含匹配并读取选中文本。"""
    await driver.page.goto(f"{local_http_server}/select2.html")
    snapshot = await driver.snapshot()
    combo = next(
        element
        for element in snapshot.elements
        if element.role == "combobox" and element.name == "国家"
    )
    selected = await driver.choose(combo, option="china")
    assert selected == "China"
    assert await driver.page.evaluate(
        "window.__selectedCountry"
    ) == "China"
    value = await driver.read(kind="value", element=combo)
    assert value == "China"


@pytest.mark.asyncio
async def test_choose_select2_missing_option_lists_available(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """选项不存在时错误应列出当前可选选项文本。"""
    await driver.page.goto(f"{local_http_server}/select2.html")
    snapshot = await driver.snapshot()
    combo = next(
        element
        for element in snapshot.elements
        if element.role == "combobox" and element.name == "国家"
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.choose(combo, option="不存在", timeout_ms=200)
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.TIMEOUT
    assert "当前可选选项" in message
    assert "China" in message
    assert "Japan" in message
    assert "France" in message


@pytest.mark.asyncio
async def test_fill_and_type_locate_inner_combobox_input(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """fill/type 遇到 combobox 容器或 Select2 时应定位内部输入框。"""
    await driver.page.goto(f"{local_http_server}/select2.html")
    snapshot = await driver.snapshot()
    city_combo = next(
        element
        for element in snapshot.elements
        if element.role == "combobox" and element.name == "城市"
    )
    await driver.fill(city_combo, "上海")
    assert await driver.page.input_value("#city-search") == "上海"
    assert await driver.page.evaluate("window.__cityValue") == "上海"

    country_combo = next(
        element
        for element in snapshot.elements
        if element.role == "combobox" and element.name == "国家"
    )
    await driver.type_text(country_combo, "Jap", delay_ms=10)
    assert (
        await driver.page.locator(
            ".select2-search__field"
        ).input_value()
        == "Jap"
    )


@pytest.mark.asyncio
async def test_read_value_non_input_combobox_fallback(
    driver: PlaywrightDriver,
) -> None:
    """read(value) 对非 input combobox 应回退读取文本而非报错。"""
    await driver.page.set_content(
        '<span id="box" role="combobox" aria-label="选择">当前值</span>'
    )
    descriptor = ElementDescriptor(
        ref="e1",
        role="combobox",
        name="选择",
        tag="span",
        css_path="#box",
    )
    assert await driver.read(kind="value", element=descriptor) == "当前值"
