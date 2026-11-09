"""自定义 JS 元素过滤器单元测试。"""

import pytest

from artemis_web.drivers.types import ElementDescriptor
from artemis_web.perception.filter import ElementFilter, FilterValidationError


@pytest.mark.asyncio
async def test_filter_keeps_subset(driver_page) -> None:
    """过滤器应只保留 JS 返回的元素子集。"""
    elements = [
        ElementDescriptor(ref="i1", name="广告"),
        ElementDescriptor(ref="i2", name="搜索"),
    ]
    element_filter = ElementFilter(
        js_source=(
            "(elements) => elements"
            ".filter(e => e.name !== '广告')"
            ".map(e => ({ref: e.ref}))"
        )
    )
    result = await element_filter.apply(driver_page, elements)
    assert [element.name for element in result] == ["搜索"]


@pytest.mark.asyncio
async def test_filter_can_override_display_name(driver_page) -> None:
    """允许改写展示字段，但不改变定位字段。"""
    elements = [ElementDescriptor(ref="i1", name="旧名称", css_path="#x")]
    element_filter = ElementFilter(
        js_source="(elements) => [{ref: elements[0].ref, name: '新名称'}]"
    )
    result = await element_filter.apply(driver_page, elements)
    assert result[0].name == "新名称"
    assert result[0].css_path == "#x"


@pytest.mark.asyncio
async def test_filter_unknown_ref_fails(driver_page) -> None:
    """返回未知 ref 必须失败。"""
    element_filter = ElementFilter(js_source="(elements) => [{ref: 'nope'}]")
    with pytest.raises(FilterValidationError) as exc_info:
        await element_filter.apply(
            driver_page,
            [ElementDescriptor(ref="i1")],
        )
    assert exc_info.value.code == "unknown_ref"


@pytest.mark.asyncio
async def test_filter_empty_result_fails(driver_page) -> None:
    """返回空数组必须失败。"""
    element_filter = ElementFilter(js_source="(elements) => []")
    with pytest.raises(FilterValidationError) as exc_info:
        await element_filter.apply(
            driver_page,
            [ElementDescriptor(ref="i1")],
        )
    assert exc_info.value.code == "empty_result"


@pytest.mark.asyncio
async def test_filter_forbidden_field_fails(driver_page) -> None:
    """篡改定位字段必须失败。"""
    element_filter = ElementFilter(
        js_source="(elements) => [{ref: elements[0].ref, css_path: '#hack'}]"
    )
    with pytest.raises(FilterValidationError) as exc_info:
        await element_filter.apply(
            driver_page,
            [ElementDescriptor(ref="i1", css_path="#real")],
        )
    assert exc_info.value.code == "forbidden_field"


@pytest.mark.asyncio
async def test_filter_non_array_fails(driver_page) -> None:
    """返回值不是数组必须失败。"""
    element_filter = ElementFilter(js_source="(elements) => ({ok: true})")
    with pytest.raises(FilterValidationError) as exc_info:
        await element_filter.apply(
            driver_page,
            [ElementDescriptor(ref="i1")],
        )
    assert exc_info.value.code == "return_not_array"


@pytest.mark.asyncio
async def test_filter_execution_error_fails(driver_page) -> None:
    """JS 抛异常必须失败。"""
    element_filter = ElementFilter(js_source="(elements) => { throw new Error('boom') }")
    with pytest.raises(FilterValidationError) as exc_info:
        await element_filter.apply(
            driver_page,
            [ElementDescriptor(ref="i1")],
        )
    assert exc_info.value.code == "execution_failed"
