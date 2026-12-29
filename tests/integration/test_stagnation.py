"""无进展保护集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_stagnation_stops_before_max_steps(
    driver,
    fake_llm,
) -> None:
    """连续多次无变化时应提前停止。"""
    await driver.page.set_content(
        '<div class="alert alert-error">固定提示</div>'
        "<button>继续</button>"
    )
    fake_llm.responses = [{"action": "read", "kind": "text"}] * 9
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="无进展")
    assert result.status == TaskStatus.FAILED
    assert "无进展" in result.summary
    assert result.steps < 10


@pytest.mark.asyncio
async def test_varied_actions_without_state_change_trigger_no_progress(
    driver,
) -> None:
    """换不同动作但页面状态不变时也不应绕过无进展保护。"""
    await driver.page.set_content(
        '<div class="alert alert-error">BLOCKEDLOG_HMAC_KEY 未配置</div>'
        "<button>继续</button>"
    )
    llm = _VaryingActionsLlm(
        [
            {"action": "read", "kind": "text"},
            {"action": "wait", "kind": "seconds", "seconds": 0.01},
            {"action": "press_key", "key": "Tab"},
            {"action": "scroll", "to": "bottom"},
            {"action": "read", "kind": "url"},
            {"action": "hover", "ref": "#__never__"},
            {"action": "read", "kind": "title"},
            {"action": "wait", "kind": "seconds", "seconds": 0.01},
            {"action": "read", "kind": "text"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=12)
    result = await runner.run(goal="多动作空转")
    assert result.status == TaskStatus.FAILED
    assert result.error == "no_progress"
    assert "页面错误/警告" in result.summary
    assert "BLOCKEDLOG_HMAC_KEY" in result.summary


@pytest.mark.asyncio
async def test_change_on_step_eight_resets_no_progress_on_next_observation(
    driver,
) -> None:
    """第 8 步动作改变页面时，下一步观察到新快照后不应误判无进展。"""
    await driver.page.set_content(
        '<p id="state">静态页面</p>'
        '<button onclick="document.getElementById(\'state\')'
        '.textContent=\'已改变\'">改变页面</button>'
    )
    llm = _SequenceLlm(
        [
            *[{"action": "read", "kind": "text"} for _ in range(7)],
            {"action": "click", "ref": "e1"},
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=12)
    result = await runner.run(goal="第 8 步改变页面")
    assert result.status == TaskStatus.SUCCESS
    assert result.error is None
    assert result.steps == 9
    actions = [step.action.get("action") for step in runner.transcript.steps]
    assert actions[7] == "click"
    assert await driver.page.locator("#state").inner_text() == "已改变"


@pytest.mark.asyncio
async def test_eight_consecutive_noop_steps_trigger_no_progress(
    driver,
) -> None:
    """真正连续 8 步页面无变化仍应触发 no_progress。"""
    await driver.page.set_content("<p>静态页面</p>")
    llm = _SequenceLlm(
        [
            *[{"action": "read", "kind": "text"} for _ in range(8)],
            {"action": "finish", "status": "success", "summary": "完成"},
        ]
    )
    runner = FlashRunner(driver=driver, llm=llm, max_steps=12)
    result = await runner.run(goal="连续无变化")
    assert result.status == TaskStatus.FAILED
    assert result.error == "no_progress"
    assert result.steps == 8
    assert len(runner.transcript.steps) == 8


class _SequenceLlm:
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


class _VaryingActionsLlm:
    """按顺序返回不同动作，且都尽量不改变页面状态。"""

    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)
        self.calls = 0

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
        """返回下一条动作；若悬停缺少 ref 则改用无目标等待。"""
        self.calls += 1
        if not self.responses:
            return {"action": "finish", "status": "success", "summary": "完成"}
        action = self.responses.pop(0)
        if action.get("action") == "hover":
            action = {"action": "wait", "kind": "seconds", "seconds": 0.01}
        return action
