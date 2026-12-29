"""分级无效滚动保护集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus

LIGHT_HINT = "滚动未改变视图，请换一种方式（点击可见目标或 read）"


class _RecordingLLM:
    """按脚本返回动作并记录每次提示词。"""

    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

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
        """记录提示词并返回下一条脚本响应。"""
        self.prompts.append(user)
        if not self.responses:
            return {"action": "finish", "status": "success", "summary": "完成"}
        return self.responses.pop(0)


@pytest.mark.asyncio
async def test_two_invalid_scrolls_add_light_hint_to_feedback(driver) -> None:
    """连续 2 次无效滚动应在下一步反馈与提示词中追加轻提示。"""
    await driver.page.set_content("<p>短页面</p>")
    llm = _RecordingLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 100},
            {"action": "scroll", "direction": "down", "delta_y": 220},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=6)
    result = await runner.run(goal="滚动短页面")
    assert result.status == TaskStatus.SUCCESS
    steps = runner.transcript.steps
    assert LIGHT_HINT not in steps[0].message
    assert LIGHT_HINT in steps[1].message
    assert LIGHT_HINT in llm.prompts[2]


@pytest.mark.asyncio
async def test_three_invalid_scrolls_escalate_and_block_same_direction(
    driver,
) -> None:
    """连续 3 次无效滚动升级强提示，改 delta 的同方向滚动触发重复保护。"""
    await driver.page.set_content("<p>短页面</p>")
    llm = _RecordingLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 100},
            {"action": "scroll", "direction": "down", "delta_y": 200},
            {"action": "scroll", "direction": "down", "delta_y": 300},
            {"action": "scroll", "direction": "down", "delta_y": 400},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=8)
    result = await runner.run(goal="滚动短页面")
    assert result.status == TaskStatus.FAILED
    assert result.error == "repeated_action"
    steps = runner.transcript.steps
    assert len(steps) == 3
    assert "强提示" in steps[2].message
    assert "同方向重复滚动" in steps[2].message


@pytest.mark.asyncio
async def test_read_does_not_reset_invalid_scroll_count(driver) -> None:
    """read 动作不应重置连续无效滚动计数。"""
    await driver.page.set_content("<p>短页面</p>")
    llm = _RecordingLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 100},
            {"action": "read", "kind": "text"},
            {"action": "scroll", "direction": "down", "delta_y": 200},
            {"action": "read", "kind": "text"},
            {"action": "scroll", "direction": "down", "delta_y": 300},
            {"action": "scroll", "direction": "down", "delta_y": 400},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=8)
    result = await runner.run(goal="滚动短页面")
    assert result.status == TaskStatus.FAILED
    assert result.error == "repeated_action"
    steps = runner.transcript.steps
    assert LIGHT_HINT in steps[2].message
    assert "强提示" in steps[4].message


@pytest.mark.asyncio
async def test_effective_scroll_and_page_change_reset_invalid_count(
    driver,
) -> None:
    """滚动生效或页面变化后应清零无效滚动计数。"""
    await driver.page.set_content(
        "<p>短页面</p>"
        '<button onclick="this.textContent=\'已点击\'">按钮</button>'
    )
    llm = _RecordingLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 100},
            {"action": "scroll", "direction": "down", "delta_y": 200},
            {"action": "click", "ref": "e1"},
            {"action": "scroll", "direction": "down", "delta_y": 300},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=8)
    result = await runner.run(goal="验证无效滚动计数清零")
    assert result.status == TaskStatus.SUCCESS
    steps = runner.transcript.steps
    # 页面变化后再次无效滚动应从 1 开始计数，不再出现轻提示。
    last_scroll = steps[3]
    assert last_scroll.action["action"] == "scroll"
    assert LIGHT_HINT not in last_scroll.message


@pytest.mark.asyncio
async def test_effective_scroll_resets_invalid_scroll_count(driver) -> None:
    """滚动生效后再次无效滚动应从第 1 次重新计数。"""
    await driver.page.set_content(
        '<div style="height:1500px">长页面</div>'
    )
    llm = _RecordingLLM(
        [
            {"action": "scroll", "direction": "down", "delta_y": 900},
            {"action": "scroll", "direction": "down", "delta_y": 900},
            {"action": "scroll", "direction": "down", "delta_y": 900},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=8)
    result = await runner.run(goal="滚动到边界")
    assert result.status == TaskStatus.SUCCESS
    steps = runner.transcript.steps
    assert steps[0].message.startswith("滚动已生效")
    # 第 2、3 步都在底部边界无效，但第 1 次有效滚动已清零计数，
    # 因此第 3 步才是连续第 2 次无效滚动并出现轻提示。
    assert LIGHT_HINT not in steps[1].message
    assert LIGHT_HINT in steps[2].message
