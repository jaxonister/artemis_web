"""clipboard 动作集成测试。"""

from typing import Any

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError


@pytest.mark.asyncio
async def test_clipboard_write_and_read(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """write 后页面与 read 都应读到相同文本。"""
    await driver.page.goto(f"{local_http_server}/clipboard.html")

    result = await driver.clipboard(operation="write", text="hello 剪贴板")
    assert result == "ok"
    assert await driver.clipboard(operation="read") == "hello 剪贴板"

    # 页面自身读取同一剪贴板内容
    await driver.page.click("#read-btn")
    await driver.page.wait_for_function(
        "window.__clipboardRead === 'hello 剪贴板'"
    )
    assert (
        await driver.page.locator("#output").inner_text()
        == "hello 剪贴板"
    )


@pytest.mark.asyncio
async def test_clipboard_read_text_written_by_page(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """read 应读取页面脚本写入的文本。"""
    await driver.page.goto(f"{local_http_server}/clipboard.html")
    await driver.clipboard(operation="write", text="seed")
    await driver.page.fill("#clip-input", "来自页面")
    await driver.page.click("#write-btn")
    await driver.page.wait_for_function(
        "window.__clipboardWritten === '来自页面'"
    )
    assert await driver.clipboard(operation="read") == "来自页面"


@pytest.mark.asyncio
async def test_clipboard_rejects_non_http_origin(
    driver: PlaywrightDriver,
) -> None:
    """about:blank / data: 等无真实源页面应报清晰错误。"""
    with pytest.raises(ActionError) as exc_info:
        await driver.clipboard(operation="read")
    assert "about:blank" in exc_info.value.message
    assert exc_info.value.error_type == ErrorType.NAVIGATION_ERROR

    await driver.page.goto("data:text/html,<h1>clipboard</h1>")
    with pytest.raises(ActionError) as exc_info:
        await driver.clipboard(operation="write", text="x")
    assert "data:" in exc_info.value.message
    assert "http/https" in exc_info.value.message


@pytest.mark.asyncio
async def test_clipboard_without_page_raises_action_error() -> None:
    """页面尚未打开时应返回清晰 ActionError。"""
    driver = PlaywrightDriver()
    with pytest.raises(ActionError) as exc_info:
        await driver.clipboard(operation="read")
    assert "页面尚未打开" in exc_info.value.message


@pytest.mark.asyncio
async def test_clipboard_permission_denied_is_reported(
    driver: PlaywrightDriver,
    local_http_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """未授予权限时权限拒绝应转换为清晰 ActionError。"""
    await driver.page.goto(f"{local_http_server}/clipboard.html")

    async def _noop_grant(origin: str, operation: str) -> None:
        return None

    monkeypatch.setattr(driver, "_grant_clipboard_permission", _noop_grant)
    with pytest.raises(ActionError) as exc_info:
        await driver.clipboard(operation="write", text="denied")
    assert "权限" in exc_info.value.message
    assert exc_info.value.error_type == ErrorType.UNKNOWN


@pytest.mark.asyncio
async def test_clipboard_does_not_require_eval_js(
    driver: PlaywrightDriver,
    local_http_server: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """剪贴板读写不依赖 ALLOW_EVAL_JS。"""
    from artemis_web.config.settings import settings

    monkeypatch.setattr(settings, "ALLOW_EVAL_JS", False)
    await driver.page.goto(f"{local_http_server}/clipboard.html")
    await driver.clipboard(operation="write", text="no-eval")
    assert await driver.clipboard(operation="read") == "no-eval"


@pytest.mark.asyncio
async def test_runner_clipboard_dispatch(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm: Any,
) -> None:
    """runner 应分发 clipboard 动作并返回可读步骤消息。"""
    fake_llm.responses = [
        {"action": "navigate", "url": f"{local_http_server}/clipboard.html"},
        {
            "action": "clipboard",
            "operation": "write",
            "text": "runner文本",
        },
        {"action": "clipboard", "operation": "read"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=6)
    result = await runner.run(goal="读写剪贴板")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps]
    assert any(
        message.startswith("已写入剪贴板") and "runner文本" in message
        for message in messages
    )
    assert any(message == "读取结果：runner文本" for message in messages)
