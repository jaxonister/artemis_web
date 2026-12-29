"""contenteditable 与 iframe 富文本编辑器输入集成测试。"""

import time

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor


def _normalize(text: str) -> str:
    """折叠空白便于比较编辑器正文。"""
    return " ".join(str(text or "").split())


async def _frame_body_text(frame) -> str:
    """读取 frame body 文本内容。"""
    return _normalize(
        await frame.evaluate("() => document.body.textContent || ''")
    )


async def _open_rich_editors(driver: PlaywrightDriver, base_url: str):
    """打开多 iframe 编辑器夹具并返回两个编辑器 frame 与下标。"""
    await driver.page.goto(f"{base_url}/rich_editors.html")
    await driver.page.wait_for_load_state("load")
    frame_one = next(
        frame for frame in driver.page.frames if frame.name == "editor-one"
    )
    frame_two = next(
        frame for frame in driver.page.frames if frame.name == "editor-two"
    )
    await frame_one.wait_for_load_state("load")
    await frame_two.wait_for_load_state("load")
    return (
        driver.page.frames.index(frame_one),
        frame_one,
        driver.page.frames.index(frame_two),
        frame_two,
    )


@pytest.mark.asyncio
async def test_type_and_fill_contenteditable_editor(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """type/fill 写入 contenteditable 正文不应逐字超时且应触发 input 事件。"""
    await driver.page.goto(f"{local_http_server}/editor.html")
    snapshot = await driver.snapshot()
    editor = next(
        element
        for element in snapshot.elements
        if element.css_path == "#editor"
    )
    long_text = "这是一段较长的富文本正文内容，用于验证快速写入。 " * 12
    started = time.monotonic()
    await driver.type_text(editor, long_text)
    elapsed = time.monotonic() - started
    assert elapsed < 2.5
    assert (
        await driver.page.locator("#editor").inner_text()
    ).strip() == long_text.strip()
    assert await driver.page.evaluate("window.__editorEvents") >= 1

    await driver.fill(editor, "fill 替换后的正文")
    assert (
        await driver.page.locator("#editor").inner_text()
    ).strip() == "fill 替换后的正文"


@pytest.mark.asyncio
async def test_type_and_fill_iframe_body_editor(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """iframe 内 contenteditable body 的 type/fill 应写入正文。"""
    await driver.page.goto(f"{local_http_server}/editor.html")
    snapshot = await driver.snapshot()
    frame_body = next(
        element
        for element in snapshot.elements
        if element.tag == "body" and element.frame_index != 0
    )
    frame = driver.page.frames[frame_body.frame_index]
    long_text = "iframe 编辑器正文快速输入验证内容。 " * 12
    started = time.monotonic()
    await driver.type_text(frame_body, long_text)
    elapsed = time.monotonic() - started
    assert elapsed < 2.5
    assert (
        " ".join((await frame.locator("body").inner_text()).split())
        == " ".join(long_text.split())
    )

    await driver.fill(frame_body, "iframe fill 替换正文")
    assert (
        " ".join((await frame.locator("body").inner_text()).split())
        == "iframe fill 替换正文"
    )


@pytest.mark.asyncio
async def test_fill_iframe_editor_only_changes_target_frame(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """向第二个 iframe 编辑器写入时，只有目标 frame 内容变化。"""
    _, frame_one, frame_two_index, frame_two = await _open_rich_editors(
        driver,
        local_http_server,
    )
    assert await _frame_body_text(frame_one) == "左侧初始正文"
    assert await _frame_body_text(frame_two) == "右侧初始正文"
    descriptor = ElementDescriptor(
        ref="e2",
        tag="p",
        xpath="//p",
        frame_index=frame_two_index,
    )

    await driver.fill(descriptor, "右侧更新内容")

    assert await _frame_body_text(frame_two) == "右侧更新内容"
    assert await _frame_body_text(frame_one) == "左侧初始正文"
    assert await frame_two.evaluate("window.__inputEvents") >= 1
    assert await frame_one.evaluate("window.__inputEvents") == 0


@pytest.mark.asyncio
async def test_type_text_iframe_body_editor_respects_clear_first(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """描述符指向 body 内 <p> 时应写入可编辑 body，并保留 clear_first 语义。"""
    frame_one_index, frame_one, _, frame_two = await _open_rich_editors(
        driver,
        local_http_server,
    )
    descriptor = ElementDescriptor(
        ref="e1",
        tag="p",
        xpath="//p",
        frame_index=frame_one_index,
    )

    await driver.type_text(descriptor, "追加内容", clear_first=False)
    assert (
        await _frame_body_text(frame_one) == "左侧初始正文 追加内容"
    )
    assert await _frame_body_text(frame_two) == "右侧初始正文"

    await driver.type_text(descriptor, "替换内容", clear_first=True)
    assert await _frame_body_text(frame_one) == "替换内容"
    assert await _frame_body_text(frame_two) == "右侧初始正文"


@pytest.mark.asyncio
async def test_rich_editor_write_verification_failure_is_reported(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """写入后内容与期望不一致时应返回清晰的校验失败错误。"""
    await driver.page.goto(f"{local_http_server}/rich_editors.html")
    snapshot = await driver.snapshot()
    rejecting = next(
        element
        for element in snapshot.elements
        if element.name == "拒绝写入编辑器"
    )

    with pytest.raises(ActionError) as exc_info:
        await driver.fill(rejecting, "无法写入的内容")

    assert "富文本写入校验失败" in exc_info.value.message
    assert "拒绝写入编辑器" in exc_info.value.message


@pytest.mark.asyncio
async def test_normal_input_textarea_and_select2_keep_existing_behavior(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """普通 input/textarea 与 Select2 输入逻辑不受富文本改动影响。"""
    await driver.page.goto(f"{local_http_server}/rich_editors.html")
    snapshot = await driver.snapshot()
    plain_input = next(
        element
        for element in snapshot.elements
        if element.name == "普通输入"
    )
    textarea = next(
        element
        for element in snapshot.elements
        if element.name == "普通多行输入"
    )

    await driver.fill(plain_input, "普通输入值")
    await driver.type_text(textarea, "多行内容", delay_ms=5)

    assert await driver.page.input_value("#plain-input") == "普通输入值"
    assert await driver.page.input_value("#plain-textarea") == "多行内容"

    await driver.page.goto(f"{local_http_server}/select2.html")
    select2_snapshot = await driver.snapshot()
    city_combo = next(
        element
        for element in select2_snapshot.elements
        if element.role == "combobox" and element.name == "城市"
    )
    await driver.fill(city_combo, "上海")
    assert await driver.page.input_value("#city-search") == "上海"
