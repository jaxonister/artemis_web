"""完成校验与 finish 拒绝集成测试。"""

import pytest

from artemis_web.agents.flash.finish_checker import FinishVerdict
from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


class FakeFinishChecker:
    """按顺序返回完成校验结论。"""

    def __init__(self, verdicts: list[FinishVerdict]) -> None:
        self.verdicts = list(verdicts)
        self.calls = 0

    async def check(self, **kwargs) -> FinishVerdict:
        self.calls += 1
        if not self.verdicts:
            return FinishVerdict(completed=True)
        return self.verdicts.pop(0)


@pytest.mark.asyncio
async def test_rejected_finish_continues_then_succeeds(
    driver,
    fake_llm,
) -> None:
    """完成校验失败时应继续执行，下一次校验通过后结束。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "第一次"},
        {"action": "finish", "status": "success", "summary": "第二次"},
    ]
    checker = FakeFinishChecker(
        [
            FinishVerdict(completed=False, reason="缺少上传", missing=["上传"]),
            FinishVerdict(completed=True),
        ]
    )
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=5,
        finish_checker=checker,
    )
    result = await runner.run(goal="上传文件")
    assert result.status is TaskStatus.SUCCESS
    assert result.steps == 2
    assert checker.calls == 2
    assert runner.transcript.steps[0].action["action"] == "finish_check"
    assert "完成校验未通过" in runner.transcript.steps[0].message


@pytest.mark.asyncio
async def test_finish_check_rejection_limit_fails_task(
    driver,
    fake_llm,
) -> None:
    """连续多次校验不通过时应失败，不能无限重试。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "声称完成"}
    ] * 5
    checker = FakeFinishChecker(
        [FinishVerdict(completed=False, reason="无证据")] * 5
    )
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=10,
        finish_checker=checker,
    )
    result = await runner.run(goal="完成任务")
    assert result.status is TaskStatus.FAILED
    assert result.error == "finish_unverified"
    assert checker.calls == 3
