"""完成校验与 finish 拒绝集成测试。"""

import asyncio
import time

import pytest

from artemis_web.agents.flash.finish_checker import FinishChecker, FinishVerdict
from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.constants import (
    ERROR_CODE_FINISH_CHECK_UNAVAILABLE,
    ERROR_CODE_STEP_TIMEOUT,
)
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


class SlowFinishChecker:
    """耗时超过普通单步超时的完成校验器。"""

    def __init__(self, *, delay: float) -> None:
        self.delay = delay
        self.calls = 0

    async def check(self, **kwargs) -> FinishVerdict:
        self.calls += 1
        await asyncio.sleep(self.delay)
        return FinishVerdict(completed=True)


class FlakyTimeoutFinishChecker:
    """首次校验超时，重试成功。"""

    def __init__(self) -> None:
        self.calls = 0

    async def check(self, **kwargs) -> FinishVerdict:
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("finish check timeout")
        return FinishVerdict(completed=True)


class AlwaysTimeoutFinishChecker:
    """每次校验都超时。"""

    def __init__(self) -> None:
        self.calls = 0

    async def check(self, **kwargs) -> FinishVerdict:
        self.calls += 1
        raise TimeoutError("finish check timeout")


class TimeoutOnceCheckerLlm:
    """首次完成校验模型调用超时，第二次成功。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete_json(self, **kwargs) -> dict:
        self.calls += 1
        if self.calls == 1:
            raise TimeoutError("gateway timeout")
        return {"completed": True, "reason": "证据齐全", "missing": []}


class AlwaysTimeoutCheckerLlm:
    """每次完成校验模型调用都超时。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete_json(self, **kwargs) -> dict:
        self.calls += 1
        raise TimeoutError("gateway timeout")


@pytest.mark.asyncio
async def test_finish_checker_retries_timeout_once_then_succeeds() -> None:
    """完成校验模型调用首次超时后应自动重试一次并成功。"""
    llm = TimeoutOnceCheckerLlm()
    checker = FinishChecker(llm)
    verdict = await checker.check(
        goal="核对任务",
        summary="完成",
        steps=[],
        url="https://x.test",
        title="示例",
        page_text="页面文本",
    )
    assert verdict.completed is True
    assert verdict.is_infrastructure_error is False
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_finish_checker_reports_infrastructure_error_after_retry() -> None:
    """连续超时后返回基础设施错误标记而非业务驳回。"""
    llm = AlwaysTimeoutCheckerLlm()
    checker = FinishChecker(llm)
    verdict = await checker.check(
        goal="核对任务",
        summary="完成",
        steps=[],
        url="https://x.test",
        title="示例",
        page_text="页面文本",
    )
    assert verdict.completed is False
    assert verdict.is_infrastructure_error is True
    assert "完成校验调用失败" in verdict.reason
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_slow_finish_check_allowed_beyond_step_timeout(
    driver,
    fake_llm,
) -> None:
    """完成校验耗时超过单步超时但小于专用超时时任务应成功。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "完成"}
    ]
    checker = SlowFinishChecker(delay=1.1)
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=3,
        step_timeout_seconds=0.8,
        finish_check_timeout_seconds=3.0,
        finish_checker=checker,
    )
    result = await runner.run(goal="验证完成校验超时")
    assert result.status is TaskStatus.SUCCESS
    assert result.error is None
    assert checker.calls == 1
    assert runner.transcript.steps[-1].action["action"] == "finish"
    assert "finish_check_ms" in runner.transcript.steps[-1].timings


@pytest.mark.asyncio
async def test_finish_check_timeout_retry_succeeds(
    driver,
    fake_llm,
) -> None:
    """首次完成校验超时应自动重试一次并成功。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "完成"}
    ]
    checker = FlakyTimeoutFinishChecker()
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=3,
        finish_check_timeout_seconds=3.0,
        finish_checker=checker,
    )
    result = await runner.run(goal="重试完成校验")
    assert result.status is TaskStatus.SUCCESS
    assert checker.calls == 2
    assert all(
        step.action.get("action") != "finish_check"
        for step in runner.transcript.steps
    )


@pytest.mark.asyncio
async def test_finish_check_consecutive_timeouts_fail_with_clear_error(
    driver,
    fake_llm,
) -> None:
    """连续基础设施失败应记录 finish_check 错误步骤并以专用错误码结束。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "第一次"},
        {"action": "finish", "status": "success", "summary": "第二次"},
    ]
    checker = AlwaysTimeoutFinishChecker()
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=5,
        finish_check_timeout_seconds=3.0,
        finish_checker=checker,
    )
    result = await runner.run(goal="完成校验连续超时")
    assert result.status is TaskStatus.FAILED
    assert result.error == ERROR_CODE_FINISH_CHECK_UNAVAILABLE
    assert result.error != ERROR_CODE_STEP_TIMEOUT
    assert runner._finish_rejections == 0
    error_steps = [
        step
        for step in runner.transcript.steps
        if step.action.get("action") == "finish_check"
        and step.status == "error"
    ]
    assert len(error_steps) == 2
    assert all("完成校验超时/不可用" in step.message for step in error_steps)
    assert checker.calls == 4


@pytest.mark.asyncio
async def test_finish_check_does_not_exceed_remaining_task_time(
    driver,
    fake_llm,
) -> None:
    """任务剩余时间小于完成校验专用超时时，不得突破任务总超时。"""
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "完成"}
    ]
    checker = SlowFinishChecker(delay=5.0)
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=3,
        task_timeout_seconds=1.2,
        step_timeout_seconds=5.0,
        finish_check_timeout_seconds=5.0,
        finish_checker=checker,
    )
    started = time.monotonic()
    result = await runner.run(goal="任务剩余时间不足")
    elapsed = time.monotonic() - started
    assert result.status is TaskStatus.FAILED
    assert result.error == "timeout"
    assert result.error != ERROR_CODE_STEP_TIMEOUT
    assert "任务执行超时" in result.summary
    assert elapsed < 2.5
