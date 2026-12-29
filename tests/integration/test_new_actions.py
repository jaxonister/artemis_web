"""新增动作集成测试。"""

from pathlib import Path

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError
from artemis_web.perception.extractor import DomExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


async def _elements(driver_page):
    return await DomExtractor().extract(driver_page)


def _by_name(elements, name):
    return next(element for element in elements if element.name == name)


@pytest.mark.asyncio
async def test_type_clear_erase_and_focus(driver_page) -> None:
    """逐字输入、清空、删除、聚焦应正常工作。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    text_input = _by_name(elements, "文本输入")
    driver = PlaywrightDriver.from_page(driver_page)

    await driver.type_text(text_input, "hello")
    assert await driver_page.input_value("#text") == "hello"
    assert await driver_page.evaluate("window.__inputCount") >= 1

    await driver.erase(text_input, chars=2)
    assert await driver_page.input_value("#text") == "hel"

    await driver.focus_and_clear(text_input)
    assert await driver_page.input_value("#text") == ""

    await driver.focus(text_input)
    assert await driver_page.evaluate(
        "document.activeElement.id"
    ) == "text"


@pytest.mark.asyncio
async def test_upload_file(driver_page, tmp_path: Path) -> None:
    """文件上传应写入 input.files。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    file_input = _by_name(elements, "上传文件")
    upload_file = tmp_path / "demo.txt"
    upload_file.write_text("hello", encoding="utf-8")
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.upload(file_input, [str(upload_file)])
    assert await driver_page.evaluate(
        "document.querySelector('#file').files[0].name"
    ) == "demo.txt"


@pytest.mark.asyncio
async def test_select_by_label_and_index(driver_page) -> None:
    """下拉选择支持 label 与 index。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    city = _by_name(elements, "城市")
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.select(city, by="label", label="上海")
    assert await driver_page.input_value("select") == "sh"
    await driver.select(city, by="index", index=0)
    assert await driver_page.input_value("select") == "bj"


@pytest.mark.asyncio
async def test_select_missing_field_errors_suggest_correction(
    driver_page,
) -> None:
    """select 缺字段时应指出当前 by、缺少字段与可用纠正方式。"""
    await driver_page.set_content(
        '<select aria-label="客户">'
        '<option value="">请选择</option>'
        '<option value="1">Auto</option>'
        "</select>"
    )
    elements = await _elements(driver_page)
    customer = _by_name(elements, "客户")
    driver = PlaywrightDriver.from_page(driver_page)

    with pytest.raises(ActionError) as exc_info:
        await driver.select(customer, by="value", label="Auto")
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.UNKNOWN
    assert 'by="value"' in message
    assert "缺少 value" in message
    assert 'by="label"' in message

    with pytest.raises(ActionError) as exc_info:
        await driver.select(customer, "1", by="label")
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.UNKNOWN
    assert 'by="label"' in message
    assert "缺少 label" in message
    assert "label 字段" in message and "value" in message

    with pytest.raises(ActionError) as exc_info:
        await driver.select(customer, by="label")
    message = exc_info.value.message
    assert 'by="label"' in message
    assert "缺少 label" in message
    assert 'by="value"' in message


@pytest.mark.asyncio
async def test_click_variants(driver_page) -> None:
    """双击、右键、长按应触发对应事件。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)

    await driver.double_click(_by_name(elements, "双击按钮"))
    assert await driver_page.evaluate("window.__dbl") == 1

    await driver.right_click(_by_name(elements, "右键按钮"))
    assert await driver_page.evaluate("window.__ctx") == 1

    await driver.long_press(_by_name(elements, "长按按钮"), duration_ms=500)
    down = await driver_page.evaluate("window.__longDown")
    up = await driver_page.evaluate("window.__longUp")
    assert up - down >= 400


@pytest.mark.asyncio
async def test_drag_and_drop(driver_page) -> None:
    """元素拖拽应触发 drop 事件。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.drag(
        _by_name(elements, "拖拽源"),
        _by_name(elements, "放置区"),
    )
    assert await driver_page.evaluate("window.__dropped") == 1


@pytest.mark.asyncio
async def test_swipe_gesture(driver_page) -> None:
    """滑动应触发 mousedown/mouseup。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.swipe(
        element=_by_name(elements, "滑动区域"),
        direction="left",
        distance_percent=80,
        duration_ms=200,
    )
    assert await driver_page.evaluate("window.__swipeStart") == 1
    assert await driver_page.evaluate("window.__swipeEnd") == 1


@pytest.mark.asyncio
async def test_read_and_assertions(driver_page) -> None:
    """读取与扩展断言应正常工作。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)
    text_element = _by_name(elements, "读取内容")
    assert await driver.read(kind="text", element=text_element) == "读取内容"

    agree = _by_name(elements, "同意")
    await driver.check(agree, checked=True)
    assert await driver.is_checked(agree) is True
    assert await driver.is_enabled(_by_name(elements, "普通按钮")) is True

    link = _by_name(elements, "新标签页")
    assert await driver.read(
        kind="attribute",
        element=link,
        attribute="href",
    ) == "welcome.html"

    text_input = _by_name(elements, "文本输入")
    await driver.fill(text_input, "abc")
    assert await driver.read(kind="value", element=text_input) == "abc"


@pytest.mark.asyncio
async def test_history_reload_and_tabs(driver_page) -> None:
    """前进/后退/刷新与标签页管理应正常工作。"""
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.navigate((FIXTURES / "welcome.html").as_uri())
    await driver.navigate((FIXTURES / "login.html").as_uri())
    await driver.history("back")
    assert driver.current_url.endswith("welcome.html")
    await driver.history("forward")
    assert driver.current_url.endswith("login.html")
    await driver.reload()
    assert driver.current_url.endswith("login.html")

    await driver.new_tab((FIXTURES / "welcome.html").as_uri())
    tabs = await driver.list_tabs()
    assert len(tabs) == 2
    assert tabs[1]["is_active"] is True
    await driver.switch_tab(0)
    assert (await driver.list_tabs())[0]["is_active"] is True
    await driver.close_tab(1)
    assert len(await driver.list_tabs()) == 1


@pytest.mark.asyncio
async def test_wait_for_url_and_text(driver_page) -> None:
    """条件等待应生效。"""
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.navigate((FIXTURES / "login.html").as_uri())
    await driver.page.evaluate(
        "setTimeout(() => { location.href = 'welcome.html'; }, 200)"
    )
    await driver.wait_for(
        kind="url",
        value="welcome",
        timeout_ms=2000,
    )
    await driver.wait_for(
        kind="text",
        value="欢迎回来",
        timeout_ms=2000,
    )


@pytest.mark.asyncio
async def test_screenshot_and_container_scroll(
    driver_page,
    tmp_path: Path,
) -> None:
    """截图与容器滚动应正常工作。"""
    await driver_page.goto((FIXTURES / "actions.html").as_uri())
    elements = await _elements(driver_page)
    driver = PlaywrightDriver.from_page(driver_page)
    shot = await driver.screenshot(
        path=tmp_path / "shot.png",
        full_page=False,
    )
    assert shot.exists() and shot.stat().st_size > 0

    scrollbox = _by_name(elements, "滚动区域")
    await driver.scroll("down", element=scrollbox, delta_y=200)
    assert await driver_page.evaluate(
        "document.querySelector('#scrollbox').scrollTop"
    ) > 0


@pytest.mark.asyncio
async def test_eval_js_disabled_by_default(driver_page) -> None:
    """eval_js 默认关闭。"""
    driver = PlaywrightDriver.from_page(driver_page)
    with pytest.raises(ActionError) as exc_info:
        await driver.eval_js(script="1 + 1")
    assert exc_info.value.error_type == ErrorType.UNKNOWN


@pytest.mark.asyncio
async def test_click_sequence_and_assertion_ledger(
    driver,
    fake_llm,
) -> None:
    """连续点击与断言账本应工作。"""
    await driver.page.set_content(
        '<button onclick="window.__first=1">A</button>'
        '<button onclick="window.__second=1">B</button>'
    )
    fake_llm.responses = [
        {
            "action": "click_sequence",
            "steps": [
                {"action": "click", "ref": "e1"},
                {"action": "click", "ref": "e2"},
            ],
        },
        {
            "action": "assert",
            "kind": "title_contains",
            "value": "动作演示",
        },
        {
            "action": "finish",
            "status": "success",
            "summary": "完成",
        },
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="连续点击")
    assert result.status == TaskStatus.SUCCESS
    assert await driver.page.evaluate("window.__first") == 1
    assert await driver.page.evaluate("window.__second") == 1
    assertion_step = runner.transcript.steps[1]
    assert assertion_step.assertion is not None
    assert assertion_step.assertion["status"] == "failed"


@pytest.mark.asyncio
async def test_select_non_native_combobox_appends_choose_hint(
    driver_page,
) -> None:
    """对非原生 select 执行 select 应保留原始错误并追加 choose 提示。"""
    await driver_page.set_content(
        """
        <div id="custom-combo" role="combobox" aria-label="自定义下拉">
          请选择
        </div>
        <div role="option">选项一</div>
        """
    )
    elements = await _elements(driver_page)
    custom = _by_name(elements, "自定义下拉")
    driver = PlaywrightDriver.from_page(driver_page)
    driver._action_timeout_ms = 500
    with pytest.raises(ActionError) as exc_info:
        await driver.select(custom, by="label", label="选项一")
    message = exc_info.value.message
    assert "目标元素不是原生 <select>" in message
    assert "choose" in message
    assert "click 展开" in message
    assert "选择下拉项" in message
