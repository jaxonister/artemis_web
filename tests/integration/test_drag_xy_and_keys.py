"""坐标拖拽与 key_down/key_up 动作集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError


@pytest.mark.asyncio
async def test_drag_xy_moves_element(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """drag_xy 应按下、分步移动并抬起，拖拽元素产生位移。"""
    await driver.page.goto(f"{local_http_server}/drag.html")
    await driver.drag_xy(
        from_x=120,
        from_y=200,
        to_x=320,
        to_y=200,
        steps=5,
        duration_ms=100,
    )
    assert await driver.page.evaluate("window.__dragEnd") == 1
    delta = await driver.page.evaluate("window.__dx")
    assert abs(delta - 200) <= 5
    left = await driver.page.evaluate(
        "parseFloat(document.getElementById('knob').style.left)"
    )
    assert abs(left - 300) <= 5


@pytest.mark.asyncio
async def test_drag_xy_out_of_viewport_raises(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """起点或终点在视口外应给出清晰错误。"""
    await driver.page.goto(f"{local_http_server}/drag.html")
    with pytest.raises(ActionError) as exc_info:
        await driver.drag_xy(
            from_x=120,
            from_y=200,
            to_x=5000,
            to_y=200,
        )
    assert exc_info.value.error_type == ErrorType.UNKNOWN
    assert "越界" in exc_info.value.message
    assert "拖拽" in exc_info.value.message

    with pytest.raises(ActionError) as start_error:
        await driver.drag_xy(
            from_x=-1,
            from_y=200,
            to_x=200,
            to_y=200,
        )
    assert "越界" in start_error.value.message


@pytest.mark.asyncio
async def test_key_down_and_key_up_hold_shift(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """按住 Shift 输入大写字母，抬起后可观察 keyup 状态。"""
    await driver.page.goto(f"{local_http_server}/keys.html")
    await driver.page.click("#text")
    await driver.key_down("Shift")
    await driver.press_key("A", wait_feedback=False)
    await driver.key_up("Shift")
    assert await driver.page.input_value("#text") == "A"
    assert await driver.page.evaluate("window.__shiftDown") is True
    assert await driver.page.evaluate("window.__lastKeyUp") == "Shift"


@pytest.mark.asyncio
async def test_press_key_normalizes_aliases_and_keeps_unknown_error(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """常见按键别名应归一化生效，未知按键保留原有错误提示。"""
    await driver.page.goto(f"{local_http_server}/keys.html")
    await driver.press_key("Page_Down", wait_feedback=False)
    assert await driver.page.evaluate("window.__lastKeyDown") == "PageDown"
    await driver.press_key("Arrow_Down", wait_feedback=False)
    assert await driver.page.evaluate("window.__lastKeyDown") == "ArrowDown"
    await driver.press_key("Esc", wait_feedback=False)
    assert await driver.page.evaluate("window.__lastKeyDown") == "Escape"
    with pytest.raises(ActionError) as exc_info:
        await driver.press_key("TotallyUnknownKey", wait_feedback=False)
    assert "按键 TotallyUnknownKey 失败" in exc_info.value.message


@pytest.mark.asyncio
async def test_runner_drag_xy_and_keys_dispatch(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """runner 应分发 drag_xy、key_down、key_up 并记录消息。"""
    fake_llm.responses = [
        {"action": "navigate", "url": f"{local_http_server}/drag.html"},
        {
            "action": "drag_xy",
            "from_x": 120,
            "from_y": 200,
            "to_x": 220,
            "to_y": 200,
            "steps": 3,
            "duration_ms": 50,
        },
        {"action": "key_down", "key": "Control"},
        {"action": "key_up", "key": "Control"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=8)
    result = await runner.run(goal="拖拽并按键")
    assert result.status == TaskStatus.SUCCESS
    assert await driver.page.evaluate("window.__dragEnd") == 1
    messages = [step.message for step in runner.transcript.steps]
    assert any("坐标拖拽" in message for message in messages)
    assert any("按下按键 Control" in message for message in messages)
    assert any("抬起按键 Control" in message for message in messages)
