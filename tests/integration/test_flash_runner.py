"""Flash 执行循环集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus
from artemis_web.llm.parser import ActionParseError


class ParseErrorThenSuccessLLM:
    """第一次抛解析错误，第二次返回成功。"""

    def __init__(self) -> None:
        self.calls = 0

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        self.calls += 1
        if self.calls == 1:
            raise ActionParseError("坏 JSON")
        return {
            "action": "finish",
            "status": "success",
            "summary": "重试成功",
        }


@pytest.mark.asyncio
async def test_flash_runner_completes_with_fake_llm(driver, fake_llm) -> None:
    """应执行脚本动作并以 finish 结束。"""
    fake_llm.responses = [
        {"action": "navigate", "url": "data:text/html,<button>完成</button>"},
        {"action": "finish", "status": "success", "summary": "已打开页面"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="打开页面")
    assert result.status == TaskStatus.SUCCESS
    assert result.summary == "已打开页面"
    assert result.steps == 2
    timings = runner.transcript.steps[0].timings
    assert {
        "snapshot_ms",
        "llm_ms",
        "screenshot_ms",
        "action_ms",
        "feedback_ms",
    } <= set(timings)


@pytest.mark.asyncio
async def test_flash_runner_stops_at_max_steps(driver, fake_llm) -> None:
    """达到最大步数时应失败返回。"""
    fake_llm.responses = [{"action": "wait", "seconds": 0.01}] * 10
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="空转")
    assert result.status == TaskStatus.FAILED
    assert result.steps == 3


@pytest.mark.asyncio
async def test_flash_runner_without_max_steps_uses_protection(
    driver,
    fake_llm,
) -> None:
    """max_steps=0 时不按步数截断，由无进展保护停止。"""
    await driver.page.set_content(
        '<div class="alert alert-error">固定提示</div>'
    )
    fake_llm.responses = [{"action": "read", "kind": "text"}] * 10
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=0)
    result = await runner.run(goal="无进展")
    assert result.status == TaskStatus.FAILED
    assert result.error == "no_progress"
    assert result.steps >= 3


@pytest.mark.asyncio
async def test_flash_runner_rejects_human_handoff_in_headless(
    driver,
    fake_llm,
) -> None:
    """无头模式不能进入人工接管，应立即失败并说明原因。"""
    fake_llm.responses = [
        {"action": "request_human", "message": "需要验证码"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="需要人工")
    assert result.status == TaskStatus.FAILED
    assert "无头" in result.summary


@pytest.mark.asyncio
async def test_flash_runner_retries_client_parse_error(driver) -> None:
    """LLM 客户端解析失败时应带修复提示重试。"""
    llm = ParseErrorThenSuccessLLM()
    runner = FlashRunner(driver=driver, llm=llm, max_steps=3)
    result = await runner.run(goal="重试")
    assert result.status == TaskStatus.SUCCESS
    assert result.summary == "重试成功"
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_flash_runner_retries_invalid_llm_output(driver, fake_llm) -> None:
    """模型输出不合法时应重试并继续。"""
    fake_llm.responses = [
        {"not_an_action": True},
        {"action": "finish", "status": "success", "summary": "重试成功"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="重试")
    assert result.status == TaskStatus.SUCCESS
    assert result.summary == "重试成功"


class SlowLlm:
    """用于验证单步超时的假模型。"""

    async def complete_json(self, **kwargs) -> dict:
        import asyncio

        await asyncio.sleep(10)
        return {"action": "finish", "status": "success", "summary": "ok"}


@pytest.mark.asyncio
async def test_flash_runner_single_step_timeout_fails(driver) -> None:
    """单步超过配置超时应记录明确失败原因并结束任务。"""
    import time

    from artemis_web.config.constants import ERROR_CODE_STEP_TIMEOUT

    runner = FlashRunner(
        driver=driver,
        llm=SlowLlm(),
        max_steps=3,
        step_timeout_seconds=0.2,
    )
    started = time.monotonic()
    result = await runner.run(goal="单步超时")
    elapsed = time.monotonic() - started
    assert result.status is TaskStatus.FAILED
    assert result.error == ERROR_CODE_STEP_TIMEOUT
    assert "单步执行超时" in result.summary
    assert elapsed < 2
    assert runner.transcript.steps
    assert runner.transcript.steps[-1].action["action"] == "step_timeout"


@pytest.mark.asyncio
async def test_flash_runner_task_timeout_returns_failed(driver) -> None:
    """任务自身超时应返回失败结果，而不是无限等待。"""
    import time

    runner = FlashRunner(
        driver=driver,
        llm=SlowLlm(),
        max_steps=3,
        task_timeout_seconds=0.2,
        step_timeout_seconds=120,
    )
    started = time.monotonic()
    result = await runner.run(goal="任务超时")
    assert result.status is TaskStatus.FAILED
    assert result.error == "timeout"
    assert "任务执行超时" in result.summary
    assert time.monotonic() - started < 2
