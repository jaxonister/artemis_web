"""自定义 JS 提取器单元测试。"""

import time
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
async def test_timeout_mode_polls_until_content_appears(
    driver_page,
) -> None:
    """超时模式下应在预算内轮询到非空结果。"""
    await driver_page.goto(
        "data:text/html,<button>延迟按钮</button>"
    )
    await driver_page.evaluate(
        "setTimeout(() => { window.__ready = true }, 250)"
    )
    extractor = CustomJsExtractor(
        js_source=(
            "() => window.__ready"
            " ? [{xpath: '/html/body/button', name: '延迟按钮'}]"
            " : []"
        ),
        empty_timeout_seconds=2.0,
        empty_retry_interval_ms=50,
        ready_timeout_ms=200,
    )
    started = time.monotonic()
    elements = await extractor.extract(driver_page)
    elapsed = time.monotonic() - started
    assert [element.name for element in elements] == ["延迟按钮"]
    assert elapsed < 1.5


@pytest.mark.asyncio
async def test_empty_result_timeout_fails_with_wait_details(
    driver_page,
) -> None:
    """超时后仍为空应报错，且错误详情包含等待信息与 URL。"""
    await driver_page.goto(
        "data:text/html,<div>页面内容</div>"
    )
    extractor = CustomJsExtractor(
        js_source="() => []",
        empty_timeout_seconds=0.4,
        empty_retry_interval_ms=50,
        ready_timeout_ms=100,
    )
    started = time.monotonic()
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(driver_page)
    elapsed = time.monotonic() - started
    assert exc_info.value.code == "empty_result"
    detail = exc_info.value.detail
    assert "等待" in detail
    assert "重试" in detail
    assert "data:text/html" in detail
    assert elapsed >= 0.35
    assert elapsed < 2.0


@pytest.mark.asyncio
async def test_first_non_empty_result_does_not_wait(
    driver_page,
) -> None:
    """首次即返回非空数组时不应有额外等待。"""
    await driver_page.set_content("<button>立即</button>")
    extractor = CustomJsExtractor(
        js_source="() => [{xpath: '/html/body/button', name: '立即'}]",
        empty_timeout_seconds=5.0,
        empty_retry_interval_ms=500,
    )
    started = time.monotonic()
    elements = await extractor.extract(driver_page)
    assert [element.name for element in elements] == ["立即"]
    assert time.monotonic() - started < 0.5


@pytest.mark.asyncio
async def test_ready_wait_exception_keeps_polling(
    driver_page,
    monkeypatch,
) -> None:
    """wait_for_function 异常时应记录并继续轮询。"""

    async def broken_wait(*args, **kwargs) -> None:
        raise RuntimeError("wait_for_function failed")

    await driver_page.goto("data:text/html,<button>恢复</button>")
    monkeypatch.setattr(
        driver_page,
        "wait_for_function",
        broken_wait,
    )
    extractor = CustomJsExtractor(
        js_source=(
            "() => {"
            " if (window.__go) {"
            "   return [{xpath: '/html/body/button', name: '恢复'}];"
            " }"
            " window.__go = true; return [];"
            "}"
        ),
        empty_timeout_seconds=1.0,
        empty_retry_interval_ms=20,
        ready_timeout_ms=50,
    )
    elements = await extractor.extract(driver_page)
    assert [element.name for element in elements] == ["恢复"]


@pytest.mark.asyncio
async def test_closed_page_raises_execution_failed(
    driver_page,
) -> None:
    """页面关闭导致 evaluate 异常时应按既有约定报 execution_failed。"""
    page = await driver_page.context.new_page()
    await page.goto("data:text/html,<div>临时页</div>")
    await page.close()
    extractor = CustomJsExtractor(
        js_source="() => []",
        empty_timeout_seconds=0.2,
        empty_retry_interval_ms=20,
    )
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(page)
    assert exc_info.value.code == "execution_failed"


@pytest.mark.asyncio
async def test_empty_on_blank_page_allowed(driver_page) -> None:
    """初始 about:blank 返回空数组应允许且立即返回。"""
    await driver_page.goto("about:blank")
    extractor = CustomJsExtractor(
        js_source="() => []",
        empty_timeout_seconds=5.0,
    )
    started = time.monotonic()
    assert await extractor.extract(driver_page) == []
    assert time.monotonic() - started < 0.5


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


@pytest.mark.asyncio
async def test_custom_js_empty_falls_back_to_builtin(
    tmp_path,
    monkeypatch,
) -> None:
    """开启降级配置时，custom JS 超时空结果应回退到内置提取器。"""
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
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS",
        0.2,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN",
        True,
    )
    (tmp_path / "custom_extractor.js").write_text(
        "() => []",
        encoding="utf-8",
    )
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        await driver.page.goto(
            "data:text/html,<button>BuiltinButton</button>"
        )
        snapshot = await driver.snapshot()
        assert snapshot.extraction_mode == "builtin"
        assert "降级" in snapshot.extraction_warning
        assert "BuiltinButton" in {
            element.name for element in snapshot.elements
        }
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_custom_js_empty_fails_without_fallback_and_saves_scene(
    tmp_path,
    monkeypatch,
) -> None:
    """默认关闭降级时应失败，并保存失败现场截图与 DOM。"""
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
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS",
        0.2,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN",
        False,
    )
    (tmp_path / "custom_extractor.js").write_text(
        "() => []",
        encoding="utf-8",
    )
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
        trace_dir=tmp_path / "playwright",
    )
    await driver.launch()
    try:
        await driver.page.goto(
            "data:text/html,<button>FailureSceneButton</button>"
        )
        with pytest.raises(CustomJsError) as exc_info:
            await driver.snapshot()
        assert exc_info.value.code == "empty_result"
        scene = getattr(exc_info.value, "failure_scene", {})
        assert scene["screenshot"] == "screenshots/failure_snapshot.png"
        assert scene["dom_html"] == "dom/failure_snapshot.html"
        assert "data:text/html" in scene["url"]
        screenshot_path = (
            tmp_path / "screenshots" / "failure_snapshot.png"
        )
        dom_path = tmp_path / "dom" / "failure_snapshot.html"
        assert screenshot_path.exists()
        assert screenshot_path.read_bytes().startswith(b"\x89PNG")
        assert dom_path.exists()
        assert "FailureSceneButton" in dom_path.read_text(encoding="utf-8")
        assert (tmp_path / "dom" / "failure_snapshot.json").exists()
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_capture_failure_scene_handles_closed_page(
    tmp_path,
) -> None:
    """页面已关闭时保存失败现场应安全记录原因而不抛异常。"""
    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
        trace_dir=tmp_path / "playwright",
    )
    await driver.launch()
    try:
        await driver.page.goto("data:text/html,<div>临时页</div>")
        await driver.page.close()
        scene = await driver.capture_failure_scene(task_dir=tmp_path)
        assert scene["screenshot"] == ""
        assert scene["dom_html"] == ""
        assert scene["errors"]
        assert (tmp_path / "dom" / "failure_snapshot.json").exists()
    finally:
        await driver.close()


class FakeFrame:
    """可控的假 frame，用于上下文销毁重试测试。"""

    def __init__(
        self,
        *,
        extractor: CustomJsExtractor,
        errors: int = 0,
        items: list[dict] | None = None,
        always_fail: bool = False,
        fail_message: str = (
            "Execution context was destroyed, most likely because of "
            "a navigation"
        ),
    ) -> None:
        self.extractor = extractor
        self.errors = errors
        self.always_fail = always_fail
        self.fail_message = fail_message
        self.items = items or [
            {"xpath": "/html/body/button", "name": "恢复按钮"}
        ]
        self.parent_frame = None
        self.evaluate_calls = 0

    async def evaluate(self, script: str, arg=None):
        self.evaluate_calls += 1
        if script == self.extractor._js_source:
            if self.always_fail:
                raise RuntimeError(self.fail_message)
            if self.errors > 0:
                self.errors -= 1
                raise RuntimeError(self.fail_message)
            return self.items
        return [
            {
                "found": True,
                "count": 1,
                "visible": True,
                "tag": "button",
                "text": "恢复按钮",
            }
            for _ in arg or []
        ]


class FakePage:
    """可控的假 page，用于 custom_js 提取单元测试。"""

    def __init__(self, frames: list[FakeFrame]) -> None:
        self.frames = frames
        self.main_frame = frames[0]
        self.url = "data:text/html,<button>恢复按钮</button>"

    def is_closed(self) -> bool:
        return False

    async def wait_for_function(self, *args, **kwargs):
        return True

    async def evaluate(self, script: str):
        return "stable-signature"


@pytest.mark.asyncio
async def test_context_destroyed_retries_then_succeeds() -> None:
    """上下文销毁错误应有限重试，等待页面就绪后成功提取。"""
    extractor = CustomJsExtractor(
        js_source="() => []",
        context_retry_times=3,
        context_retry_interval_ms=1,
        context_retry_timeout_seconds=2.0,
        ready_timeout_ms=5,
    )
    frame = FakeFrame(extractor=extractor, errors=2)
    page = FakePage([frame])
    elements = await extractor.extract(page)  # type: ignore[arg-type]
    assert [element.name for element in elements] == ["恢复按钮"]
    # 提取 2 次失败 + 1 次成功，再加 1 次补全调用。
    assert frame.evaluate_calls == 4


@pytest.mark.asyncio
async def test_context_destroyed_exhausted_reports_code() -> None:
    """重试预算耗尽应返回 context_destroyed，便于上层识别验证页。"""
    extractor = CustomJsExtractor(
        js_source="() => []",
        context_retry_times=2,
        context_retry_interval_ms=1,
        context_retry_timeout_seconds=1.0,
        ready_timeout_ms=5,
    )
    frame = FakeFrame(extractor=extractor, always_fail=True)
    page = FakePage([frame])
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(page)  # type: ignore[arg-type]
    assert exc_info.value.code == "context_destroyed"
    assert frame.evaluate_calls == 3


@pytest.mark.asyncio
async def test_target_closed_reports_execution_failed() -> None:
    """页面关闭类错误保持 execution_failed 错误码。"""
    extractor = CustomJsExtractor(
        js_source="() => []",
        context_retry_times=1,
        context_retry_interval_ms=1,
        context_retry_timeout_seconds=0.5,
        ready_timeout_ms=5,
    )
    frame = FakeFrame(
        extractor=extractor,
        always_fail=True,
        fail_message="Target page, context or browser has been closed",
    )
    page = FakePage([frame])
    with pytest.raises(CustomJsError) as exc_info:
        await extractor.extract(page)  # type: ignore[arg-type]
    assert exc_info.value.code == "execution_failed"


@pytest.mark.asyncio
async def test_child_frame_failure_is_skipped() -> None:
    """子 frame 提取失败只跳过该 frame，不影响主 frame 元素。"""
    extractor = CustomJsExtractor(
        js_source="() => []",
        context_retry_times=0,
        ready_timeout_ms=5,
    )
    main_frame = FakeFrame(extractor=extractor)
    child_frame = FakeFrame(
        extractor=extractor,
        always_fail=True,
        fail_message="Target closed",
    )
    page = FakePage([main_frame, child_frame])
    elements = await extractor.extract(page)  # type: ignore[arg-type]
    assert [element.name for element in elements] == ["恢复按钮"]
    assert elements[0].frame_index == 0


@pytest.mark.asyncio
async def test_custom_js_names_unlabeled_input_by_name_or_id(
    driver_page,
) -> None:
    """无 placeholder 的输入框应以 name/id 属性兜底命名，且不覆盖已有 label。"""
    await driver_page.set_content(
        '<label for="named">姓名</label>'
        '<input id="named" name="full_name" placeholder="占位名">'
        '<input id="total_amt" type="text">'
    )
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    elements = await CustomJsExtractor(
        js_source=js_source,
    ).extract(driver_page)
    names = {element.name for element in elements}
    assert "姓名" in names
    assert "total_amt" in names


@pytest.mark.asyncio
async def test_custom_js_prefers_control_label_over_inner_switch_span(
    driver_page,
) -> None:
    """label 内嵌 switch 时应暴露 label，避免多个内部 span 控件。"""
    await driver_page.goto((FIXTURES / "covered_switch.html").as_uri())
    js_source = (
        PROJECT_ROOT / "filters" / "custom_extractor.js"
    ).read_text(encoding="utf-8")
    elements = await CustomJsExtractor(
        js_source=js_source,
    ).extract(driver_page)
    controls = [
        (element.tag, element.name)
        for element in elements
        if element.role in {"switch", "checkbox"}
    ]
    assert controls == [
        ("label", "Edit mode"),
        ("label", "Covered switch"),
    ]
