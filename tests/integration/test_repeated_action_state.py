"""重复动作状态感知集成测试。"""

import re

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.constants import (
    DEFAULT_KEYBOARD_LOOP_LIMIT,
    DEFAULT_STAGNATION_STEPS,
)
from artemis_web.constants import TaskStatus


class _SliderArrowLlm:
    """连续对滑块发送 ArrowLeft，最后 finish。"""

    def __init__(self, *, presses: int = 4) -> None:
        self.presses = presses
        self.calls: list[tuple[str, str]] = []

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
        """按键并读取当前滑块 ref。"""
        self.calls.append((system, user))
        if self.presses > 0:
            match = re.search(r"\[(e\d+)\][^\n]*滑块", user)
            assert match is not None, user[-2000:]
            self.presses -= 1
            return {
                "action": "press_key",
                "ref": match.group(1),
                "key": "ArrowLeft",
            }
        return {
            "action": "finish",
            "status": "success",
            "summary": "滑块调整完成",
        }


class _RepeatedMissingSelectLlm:
    """连续发送同一缺少字段的 select 动作。"""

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
        """重复返回同一失败 select 动作。"""
        match = re.search(r"\[(e\d+)\][^\n]*客户", user)
        assert match is not None, user[-2000:]
        return {
            "action": "select",
            "ref": match.group(1),
            "by": "value",
        }


@pytest.mark.asyncio
async def test_slider_press_key_value_change_not_repeated_action(
    driver,
) -> None:
    """连续 ArrowLeft 改变滑块 value 时不应触发 repeated_action。"""
    await driver.page.set_content(
        '<input type="range" min="0" max="100" value="100" '
        'aria-label="滑块">'
    )
    llm = _SliderArrowLlm(presses=4)
    runner = FlashRunner(driver=driver, llm=llm, max_steps=10)
    result = await runner.run(goal="将滑块连续向左调整")
    assert result.status == TaskStatus.SUCCESS
    assert result.error != "repeated_action"
    assert await driver.page.input_value("input") == "96"


@pytest.mark.asyncio
async def test_repeated_failing_select_without_state_change_still_stops(
    driver,
) -> None:
    """同一目标连续失败且无状态变化时仍应触发 repeated_action。"""
    await driver.page.set_content(
        '<select aria-label="客户">'
        '<option value="">请选择</option>'
        '<option value="1">Auto</option>'
        "</select>"
    )
    llm = _RepeatedMissingSelectLlm()
    runner = FlashRunner(driver=driver, llm=llm, max_steps=10)
    result = await runner.run(goal="选择客户")
    assert result.status == TaskStatus.FAILED
    assert result.error == "repeated_action"


class _UntargetedKeyLoopLlm:
    """连续发送无 ref 的 press_key，最后由脚本结束。"""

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
        """每次返回同一个没有目标元素的 press_key。"""
        return {"action": "press_key", "key": "Tab"}


@pytest.mark.asyncio
async def test_untargeted_press_key_loop_triggers_input_loop(driver) -> None:
    """连续无目标 press_key 循环应在阈值处触发保护并明确报错。"""
    await driver.page.set_content(
        """
        <p id="counter">0</p>
        <script>
          window.__count = 0;
          document.addEventListener('keydown', () => {
            window.__count += 1;
            document.getElementById('counter').textContent =
              String(window.__count);
          });
        </script>
        """
    )
    runner = FlashRunner(
        driver=driver,
        llm=_UntargetedKeyLoopLlm(),
        max_steps=DEFAULT_KEYBOARD_LOOP_LIMIT + 5,
        stagnation_steps=DEFAULT_STAGNATION_STEPS,
    )
    result = await runner.run(goal="连续按键空转")
    assert result.status == TaskStatus.FAILED
    assert result.error == "input_loop"
    assert "连续" in result.summary
    assert result.steps < DEFAULT_KEYBOARD_LOOP_LIMIT + 5


@pytest.mark.asyncio
async def test_untargeted_press_key_loop_without_state_change_stops(
    driver,
) -> None:
    """无状态变化时也会被无进展或输入循环保护提前止损。"""
    await driver.page.set_content("<p>静态页面</p>")
    runner = FlashRunner(
        driver=driver,
        llm=_UntargetedKeyLoopLlm(),
        max_steps=DEFAULT_KEYBOARD_LOOP_LIMIT + 5,
    )
    result = await runner.run(goal="静态页按键空转")
    assert result.status == TaskStatus.FAILED
    assert result.error in {"no_progress", "input_loop"}
    assert result.steps <= DEFAULT_KEYBOARD_LOOP_LIMIT


class _RepeatedFailingReadLlm:
    """连续返回同一缺少有效目标且一定失败的 read 动作。"""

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
        """重复返回同一失败动作。"""
        return {"action": "read", "kind": "value", "ref": "e999"}


@pytest.mark.asyncio
async def test_same_failing_untargeted_action_loop_stops_early(driver) -> None:
    """同一无目标动作连续失败应提前以 repeated_action 失败。"""
    await driver.page.set_content("<p>静态页面</p>")
    runner = FlashRunner(
        driver=driver,
        llm=_RepeatedFailingReadLlm(),
        max_steps=10,
        stagnation_steps=0,
    )
    result = await runner.run(goal="重复失败动作")
    assert result.status == TaskStatus.FAILED
    assert result.error == "repeated_action"
    assert "失败循环" in result.summary
    assert result.steps == 3
