"""自定义 JS 提取器单元测试。"""

from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.perception.custom_js import (
    CustomJsError,
    CustomJsExtractor,
)

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"
PROJECT_ROOT = Path(__file__).parents[2]


@pytest.mark.asyncio
async def test_delivered_custom_js_extracts_close_button(
    driver_page,
) -> None:
    """仓库内的 custom_extractor.js 应识别弹窗关闭按钮并过滤页脚。"""
    await driver_page.goto((FIXTURES / "yl_modal.html").as_uri())
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    elements = await CustomJsExtractor(
        js_source=js_source,
    ).extract(driver_page)
    names = {element.name for element in elements}
    assert "关闭" in names
    close = next(
        element for element in elements if element.name == "关闭"
    )
    assert close.container.startswith("dialog:")
    assert "关于我们" not in names
    assert "首页" not in names


@pytest.mark.asyncio
async def test_delivered_custom_js_extracts_drawn_checkbox(
    driver_page,
) -> None:
    """无文本的自绘复选框应被识别并命名。"""
    await driver_page.goto((FIXTURES / "yl_modal.html").as_uri())
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    elements = await CustomJsExtractor(
        js_source=js_source,
    ).extract(driver_page)
    checkboxes = [
        element
        for element in elements
        if element.role == "checkbox"
    ]
    assert len(checkboxes) == 1
    assert checkboxes[0].name == "复选框"
    assert checkboxes[0].xpath.endswith("/span[1]")


@pytest.mark.asyncio
async def test_custom_js_names_input_from_placeholder(
    driver_page,
) -> None:
    """输入框没有文本时应用 placeholder 作为名称。"""
    await driver_page.set_content(
        "<input placeholder='请输入手机号'>"
    )
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    elements = await CustomJsExtractor(
        js_source=js_source,
    ).extract(driver_page)
    assert elements[0].name == "请输入手机号"


@pytest.mark.asyncio
async def test_custom_js_returns_selected_elements(driver_page) -> None:
    """自定义 JS 返回的元素应被保留并补全字段。"""
    await driver_page.set_content(
        '<button aria-label="关闭">X</button>'
        "<footer><a href='/'>首页</a></footer>"
    )
    extractor = CustomJsExtractor(
        js_source=(
            "() => [{"
            "xpath: '/html/body/button',"
            "name: '关闭',"
            "container: 'dialog: 测试'"
            "}]"
        )
    )
    elements = await extractor.extract(driver_page)
    assert len(elements) == 1
    element = elements[0]
    assert element.name == "关闭"
    assert element.xpath == "/html/body/button"
    assert element.container == "dialog: 测试"
    assert element.bbox is not None


@pytest.mark.asyncio
async def test_empty_result_fails(driver_page) -> None:
    """真实页面重试后仍为空数组必须失败。"""
    await driver_page.goto(
        "data:text/html,<div>页面内容</div>"
    )
    extractor = CustomJsExtractor(
        js_source="() => []",
        empty_retry_times=2,
        empty_retry_interval_ms=10,
        ready_timeout_ms=100,
    )
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(driver_page)
    assert exc_info.value.code == "empty_result"


@pytest.mark.asyncio
async def test_empty_result_retries_until_content_appears(
    driver_page,
) -> None:
    """页面延迟渲染时，空数组应重试直到元素出现。"""
    await driver_page.goto(
        "data:text/html,<button>出现</button>"
    )
    await driver_page.evaluate(
        "setTimeout(() => { window.__ready = true }, 300)"
    )
    extractor = CustomJsExtractor(
        js_source=(
            "() => window.__ready"
            " ? [{xpath: '/html/body/button', name: '出现'}]"
            " : []"
        ),
        empty_retry_times=6,
        empty_retry_interval_ms=100,
        ready_timeout_ms=500,
    )
    elements = await extractor.extract(driver_page)
    assert [element.name for element in elements] == ["出现"]


@pytest.mark.asyncio
async def test_empty_on_blank_page_allowed(driver_page) -> None:
    """初始 about:blank 返回空数组应允许，让模型先导航。"""
    await driver_page.goto("about:blank")
    extractor = CustomJsExtractor(js_source="() => []")
    assert await extractor.extract(driver_page) == []


@pytest.mark.asyncio
async def test_non_array_result_fails(driver_page) -> None:
    """非数组返回值必须失败。"""
    extractor = CustomJsExtractor(js_source="() => ({ok: true})")
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(driver_page)
    assert exc_info.value.code == "return_not_array"


@pytest.mark.asyncio
async def test_missing_locator_fails(driver_page) -> None:
    """缺少 xpath/selector 的项必须失败。"""
    extractor = CustomJsExtractor(js_source="() => [{name: '无定位'}]")
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(driver_page)
    assert exc_info.value.code == "invalid_element"


@pytest.mark.asyncio
async def test_missing_target_is_dropped(driver_page) -> None:
    """xpath 不存在时应丢弃该元素，不终止任务。"""
    extractor = CustomJsExtractor(
        js_source="() => [{xpath: '/html/body/nope'}]"
    )
    assert await extractor.extract(driver_page) == []


@pytest.mark.asyncio
async def test_hidden_element_is_dropped(driver_page) -> None:
    """不可见元素应被丢弃，不终止任务。"""
    await driver_page.set_content(
        '<button style="display:none">隐藏</button>'
    )
    extractor = CustomJsExtractor(
        js_source="() => [{xpath: '/html/body/button'}]"
    )
    assert await extractor.extract(driver_page) == []


@pytest.mark.asyncio
async def test_invalid_element_keeps_valid_ones(driver_page) -> None:
    """单个元素失效时其余元素应正常保留。"""
    await driver_page.set_content(
        '<button>好的</button><button style="display:none">隐藏</button>'
    )
    extractor = CustomJsExtractor(
        js_source=(
            "() => ["
            "{xpath: '/html/body/button[1]', name: '好的'},"
            "{xpath: '/html/body/button[2]', name: '隐藏'}"
            "]"
        )
    )
    elements = await extractor.extract(driver_page)
    assert [element.name for element in elements] == ["好的"]


@pytest.mark.asyncio
async def test_script_error_fails(driver_page) -> None:
    """JS 抛异常必须失败。"""
    extractor = CustomJsExtractor(
        js_source="() => { throw new Error('boom') }"
    )
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(driver_page)
    assert exc_info.value.code == "execution_failed"


@pytest.mark.asyncio
async def test_driver_snapshot_uses_fixed_custom_js(
    tmp_path,
    monkeypatch,
) -> None:
    """开关开启时驱动应读取固定文件并只返回 JS 结果。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_ENABLED",
        True,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_DIR",
        tmp_path,
    )
    (tmp_path / "custom_extractor.js").write_text(
        "() => [{xpath: '/html/body/button', name: '关闭'}]",
        encoding="utf-8",
    )
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        await driver.page.set_content(
            "<button>关闭</button><footer><a>首页</a></footer>"
        )
        snapshot = await driver.snapshot()
        assert snapshot.extraction_mode == "custom_js"
        assert len(snapshot.elements) == 1
        assert snapshot.elements[0].xpath == "/html/body/button"
        assert snapshot.elements[0].name == "关闭"
    finally:
        await driver.close()
