"""滚动定位与无进展判定集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_scroll_to_top_and_bottom_handles_inner_container(
    driver,
) -> None:
    """页面滚动发生在内部容器时，to=top/bottom 仍应生效。"""
    await driver.page.set_content(
        """
        <style>
          body { margin: 0; overflow: hidden; }
          #scrollbox {
            height: 200px;
            width: 400px;
            overflow-y: auto;
            border: 1px solid #ccc;
          }
          #inner { height: 3000px; }
        </style>
        <div id="scrollbox"><div id="inner">长内容</div></div>
        """
    )
    await driver.scroll("down", to="bottom")
    bottom = await driver.page.evaluate(
        "document.querySelector('#scrollbox').scrollTop"
    )
    assert bottom > 0
    await driver.scroll("up", to="top")
    top = await driver.page.evaluate(
        "document.querySelector('#scrollbox').scrollTop"
    )
    assert top == 0


@pytest.mark.asyncio
async def test_scroll_to_top_and_bottom_handles_window(driver) -> None:
    """普通整页滚动时，to=top/bottom 应滚动 window。"""
    await driver.page.set_content(
        '<div style="height: 3000px">长页面</div>'
    )
    await driver.scroll("down", to="bottom")
    bottom = await driver.page.evaluate("window.scrollY")
    assert bottom > 0
    await driver.scroll("up", to="top")
    top = await driver.page.evaluate("window.scrollY")
    assert top == 0


@pytest.mark.asyncio
async def test_scroll_actions_count_as_progress(driver) -> None:
    """真实滚动改变滚动位置时，不应触发 no_progress。"""
    await driver.page.set_content(
        '<div style="height: 4000px">长页面</div>'
    )
    llm = _ScriptedLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 600},
            {"action": "scroll", "direction": "down", "delta_y": 600},
            {"action": "scroll", "direction": "down", "delta_y": 600},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=10)
    result = await runner.run(goal="向下滚动页面")
    assert result.status == TaskStatus.SUCCESS
    assert result.steps == 4


@pytest.mark.asyncio
async def test_scroll_to_top_sequence_does_not_trigger_no_progress(
    driver,
) -> None:
    """在内部滚动容器中执行 scroll 序列不应被误判为无进展。"""
    await driver.page.set_content(
        """
        <style>
          body { margin: 0; overflow: hidden; }
          #scrollbox {
            height: 200px;
            width: 400px;
            overflow-y: auto;
          }
          #inner { height: 3000px; }
        </style>
        <div id="scrollbox"><div id="inner">长内容</div></div>
        """
    )
    llm = _ScriptedLLM(
        [
            {"action": "scroll", "to": "bottom"},
            {"action": "scroll", "to": "top"},
            {"action": "scroll", "to": "bottom"},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=10)
    result = await runner.run(goal="在表单内来回滚动")
    assert result.status == TaskStatus.SUCCESS
    assert result.steps == 4


@pytest.mark.asyncio
async def test_noop_scroll_still_triggers_no_progress(driver) -> None:
    """滚动位置始终不变时，交替方向仍应在 8 步后触发无进展保护。"""
    await driver.page.set_content("<p>短页面</p>")
    llm = _ScriptedLLM(
        [
            {"action": "scroll", "to": "bottom"}
            if index % 2 == 0
            else {"action": "scroll", "to": "top"}
            for index in range(9)
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=10)
    result = await runner.run(goal="滚动短页面")
    assert result.status == TaskStatus.FAILED
    assert result.error == "no_progress"
    assert result.steps == 8


class _ScriptedLLM:
    """按顺序返回预设动作的假 LLM。"""

    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)

    @property
    def usage(self) -> dict[str, int]:
        """返回 token 用量占位。"""
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """返回下一条脚本响应。"""
        if not self.responses:
            return {"action": "finish", "status": "success", "summary": "完成"}
        return self.responses.pop(0)
