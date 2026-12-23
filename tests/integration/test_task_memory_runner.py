"""任务记忆在 FlashRunner 中的集成测试。"""

import re

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


class _DynamicRefLLM:
    """根据当前提示词中的 ref 返回动作，模拟跨快照的 ref 变化。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.step = 0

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
        """按步骤脚本返回动作。"""
        self.calls.append((system, user))
        self.step += 1
        if self.step == 1:
            ref = self._ref(user, "请输入需求名称")
            return {
                "action": "fill",
                "ref": ref,
                "text": "嵌入式",
                "memory": "已填写需求名称，尚未提交",
            }
        if self.step == 2:
            ref = self._ref(user, "请输入需求名称")
            return {"action": "fill", "ref": ref, "text": "嵌入式"}
        return {
            "action": "finish",
            "status": "success",
            "summary": "完成",
        }

    @staticmethod
    def _ref(prompt: str, placeholder: str) -> str:
        match = re.search(
            rf'\[(e\d+)\][^\n]*placeholder="{placeholder}"',
            prompt,
        )
        assert match is not None, prompt[-2000:]
        return match.group(1)


class _FailedFillLLM:
    """先填写一个不会持久化的字段，再结束任务。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.step = 0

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
        """返回填写与结束动作。"""
        self.calls.append((system, user))
        self.step += 1
        if self.step == 1:
            match = re.search(
                r'\[(e\d+)\][^\n]*placeholder="提出日期"',
                user,
            )
            assert match is not None, user[-2000:]
            return {
                "action": "fill",
                "ref": match.group(1),
                "text": "2025-06-01",
            }
        return {
            "action": "finish",
            "status": "success",
            "summary": "完成",
        }


@pytest.mark.asyncio
async def test_runner_memory_and_duplicate_fill_skip(driver) -> None:
    """已填字段进入任务记忆，同值重复填写被跳过。"""
    await driver.page.set_content(
        '<input id="name" placeholder="请输入需求名称">'
    )
    llm = _DynamicRefLLM()
    runner = FlashRunner(driver=driver, llm=llm, max_steps=5)
    result = await runner.run(goal="填写需求名称")
    assert result.status == TaskStatus.SUCCESS

    second_prompt = llm.calls[1][1]
    assert "<task_memory>" in second_prompt
    assert "当前页面已填字段（已验证）" in second_prompt
    assert "嵌入式" in second_prompt
    assert "已填写需求名称，尚未提交" in second_prompt
    assert 'value="嵌入式"' in second_prompt

    skipped_step = runner.transcript.steps[1]
    assert skipped_step.action["action"] == "fill"
    assert "已跳过重复填写" in skipped_step.message
    assert await driver.page.input_value("#name") == "嵌入式"


@pytest.mark.asyncio
async def test_runner_records_not_persisted_fill_attempt(driver) -> None:
    """fill 后值被页面重置时记录未生效尝试。"""
    await driver.page.set_content(
        """
        <input
          id="date"
          placeholder="提出日期"
          oninput="this.value = ''"
        >
        """
    )
    llm = _FailedFillLLM()
    runner = FlashRunner(driver=driver, llm=llm, max_steps=5)
    result = await runner.run(goal="填写提出日期")
    assert result.status == TaskStatus.SUCCESS
    second_prompt = llm.calls[1][1]
    assert "未生效尝试" in second_prompt
    assert "2025-06-01" in second_prompt
    assert "填写后字段值为空" in second_prompt
    assert "当前页面已填字段（已验证）" not in second_prompt
