"""iframe 正文与表格读取集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.constants import (
    DEFAULT_FRAMES_TEXT_TOTAL_LIMIT,
    DEFAULT_FRAME_TEXT_SUMMARY_LIMIT,
)
from artemis_web.constants import ErrorType
from artemis_web.drivers.types import (
    ActionError,
    ElementDescriptor,
    PageSnapshot,
)
from artemis_web.llm.schemas import ReadAction


@pytest.mark.asyncio
async def test_read_iframe_text_by_frame_index(driver) -> None:
    """应能按 frame_index 读取 iframe 正文。"""
    await driver.page.set_content(
        '<iframe srcdoc="<body>父 iframe 文本</body>"></iframe>'
    )
    await driver.page.wait_for_timeout(200)
    text = await driver.read(kind="text", frame_index=1)
    assert "父 iframe 文本" in text


@pytest.mark.asyncio
async def test_read_text_ignores_hidden_modal(driver) -> None:
    """隐藏的 dialog 不应导致页面正文读取为空。"""
    await driver.page.set_content(
        """
        <div role="dialog" style="display:none">隐藏弹窗</div>
        <main>页面正文内容</main>
        """
    )
    text = await driver.read(kind="text")
    assert "页面正文内容" in text


@pytest.mark.asyncio
async def test_read_html_table(driver) -> None:
    """应能读取标准 HTML 表格。"""
    await driver.page.set_content(
        """
        <table>
          <tr><th>Name</th><th>Status</th></tr>
          <tr><td>John</td><td>Pending</td></tr>
        </table>
        """
    )
    text = await driver.read(kind="table")
    assert "Name | Status" in text
    assert "John | Pending" in text


@pytest.mark.asyncio
async def test_read_role_table(driver) -> None:
    """应能读取 ARIA role=table 的 div 表格。"""
    await driver.page.set_content(
        """
        <div role="table">
          <div role="row">
            <div role="columnheader">姓名</div>
            <div role="columnheader">状态</div>
          </div>
          <div role="row">
            <div role="cell">张三</div>
            <div role="cell">已批准</div>
          </div>
        </div>
        """
    )
    text = await driver.read(kind="table")
    assert "姓名 | 状态" in text
    assert "张三 | 已批准" in text


@pytest.mark.asyncio
async def test_runner_read_table_action(driver, fake_llm) -> None:
    """ReadAction 的 table 类型应把表格文本返回给模型。"""
    await driver.page.set_content(
        "<table><tr><td>A</td><td>B</td></tr></table>"
    )
    runner = FlashRunner(driver=driver, llm=fake_llm)
    message = await runner._execute(
        action=ReadAction(kind="table"),
        snapshot=PageSnapshot(url=driver.current_url, title="表格"),
    )
    assert "读取结果" in message
    assert "A | B" in message


@pytest.mark.asyncio
async def test_missing_frame_index_errors_with_frame_count(driver) -> None:
    """页面级读取 frame_index 越界时应明确报错并给出当前 frame 数。"""
    await driver.page.set_content("<main>仅主页面</main>")
    calls = [
        {"kind": "text", "frame_index": 1},
        {"kind": "table", "frame_index": 2},
        {"kind": "attribute", "frame_index": 3, "attribute": "src"},
    ]
    for kwargs in calls:
        with pytest.raises(ActionError) as exc_info:
            await driver.read(**kwargs)
        message = exc_info.value.message
        assert exc_info.value.error_type == ErrorType.NOT_FOUND
        assert f"frame_index={kwargs['frame_index']}" in message
        assert "当前页面共有 1 个 frame" in message
        assert "可用索引范围为 0–0" in message
        assert "刷新快照" in message
        assert "等待 iframe 加载后重试" in message


@pytest.mark.asyncio
async def test_missing_frame_index_lists_total_frames_with_iframe(
    driver,
) -> None:
    """存在 iframe 时越界错误应包含实际 frame 总数与范围。"""
    await driver.page.set_content(
        '<iframe srcdoc="<body>子页文本</body>"></iframe>'
    )
    await driver.page.wait_for_timeout(200)
    with pytest.raises(ActionError) as exc_info:
        await driver.read(kind="text", frame_index=9)
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "当前页面共有 2 个 frame" in message
    assert "可用索引范围为 0–1" in message


@pytest.mark.asyncio
async def test_stale_element_frame_index_errors_without_main_fallback(
    driver,
) -> None:
    """元素所在 frame_index 不存在时应报错，不得退回主页面定位。"""
    await driver.page.set_content(
        "<button id='btn' onclick='window.__clicked=1'>按钮</button>"
    )
    element = ElementDescriptor(
        ref="e1",
        role="button",
        name="按钮",
        tag="button",
        css_path="#btn",
        frame_index=2,
    )
    with pytest.raises(ActionError) as exc_info:
        await driver.click(element)
    message = exc_info.value.message
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "frame_index=2" in message
    assert "当前页面共有 1 个 frame" in message
    assert "刷新快照" in message
    assert await driver.page.evaluate("window.__clicked") is None

    with pytest.raises(ActionError) as exc_info:
        await driver.read(kind="text", element=element)
    assert exc_info.value.error_type == ErrorType.NOT_FOUND
    assert "frame_index=2" in exc_info.value.message


@pytest.mark.asyncio
async def test_read_text_appends_visible_child_frames_summary(
    driver,
) -> None:
    """未指定 frame_index 时正文应追加可见子 frame 摘要，显式指定则不追加。"""
    await driver.page.set_content(
        """
        <main>主页面文本</main>
        <iframe srcdoc="<body>子框架文本</body>"></iframe>
        """
    )
    await driver.page.wait_for_timeout(200)
    main_only = await driver.read(kind="text", frame_index=0)
    assert "主页面文本" in main_only
    assert "子框架文本" not in main_only

    full_text = await driver.read(kind="text")
    assert "主页面文本" in full_text
    assert "[frame=1] 子框架文本" in full_text

    explicit = await driver.read(kind="text", frame_index=1)
    assert "子框架文本" in explicit
    assert "主页面文本" not in explicit
    assert "[frame=" not in explicit


@pytest.mark.asyncio
async def test_read_text_frame_summary_truncates_limits(driver) -> None:
    """子 frame 摘要应遵守单 frame 与总附加长度上限。"""
    await driver.page.set_content(
        '<main>主页面</main><iframe srcdoc="'
        + "甲" * 3000
        + '"></iframe>'
    )
    await driver.page.wait_for_timeout(200)
    main_text = await driver.read(kind="text", frame_index=0)
    full_text = await driver.read(kind="text")
    assert full_text.startswith(main_text)
    appended = full_text[len(main_text):]
    assert "[frame=1] " in appended
    body = appended.split("[frame=1] ", 1)[1].strip()
    assert len(body) == DEFAULT_FRAME_TEXT_SUMMARY_LIMIT

    frames_html = "".join(
        '<iframe srcdoc="'
        + "乙" * 2200
        + f'第{index}框"></iframe>'
        for index in range(1, 4)
    )
    await driver.page.set_content(f"<main>主页面</main>{frames_html}")
    await driver.page.wait_for_timeout(300)
    main_text = await driver.read(kind="text", frame_index=0)
    full_text = await driver.read(kind="text")
    appended = full_text[len(main_text):]
    assert appended.startswith("\n\n")
    assert len(appended) - 2 <= DEFAULT_FRAMES_TEXT_TOTAL_LIMIT


@pytest.mark.asyncio
async def test_read_text_skips_hidden_and_failed_child_frames(
    driver,
    monkeypatch,
) -> None:
    """隐藏子 frame 与读取失败的 frame 应被跳过且不影响主页面文本。"""
    await driver.page.set_content(
        """
        <main>主页面文本</main>
        <iframe srcdoc="<body>隐藏框架文本</body>"
                style="display:none"></iframe>
        <iframe srcdoc="<body>读取失败框架文本</body>"></iframe>
        """
    )
    await driver.page.wait_for_timeout(200)
    frames = list(driver.page.frames)
    target = frames[-1]

    async def _fail(*args, **kwargs):
        raise RuntimeError("cross-origin denied")

    monkeypatch.setattr(target, "evaluate", _fail)
    text = await driver.read(kind="text")
    assert "主页面文本" in text
    assert "隐藏框架文本" not in text
    assert "读取失败框架文本" not in text
