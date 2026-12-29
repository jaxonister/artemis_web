"""batch 校验失败拆分为单步动作的集成测试。"""

from pathlib import Path

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_batch_with_navigate_splits_into_single_steps(
    driver,
    fake_llm,
) -> None:
    """batch 含 navigate 时应按原始顺序拆成独立步骤，不重复请求模型。"""
    page_url = (
        "data:text/html;charset=utf-8,"
        "<button onclick=\"this.textContent='clicked'\">click me</button>"
    )
    fake_llm.responses = [
        {
            "action": "batch",
            "steps": [
                {"action": "navigate", "url": page_url},
                {"action": "click", "ref": "e1"},
            ],
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="批量拆分")
    assert result.status is TaskStatus.SUCCESS
    actions = [step.action.get("action") for step in runner.transcript.steps]
    assert "batch" not in actions
    assert actions[:2] == ["navigate", "click"]
    assert await driver.page.locator("button").inner_text() == "clicked"
    # 拆出的子步骤不额外请求模型：只有原始 batch 与 finish 两次调用。
    assert len(fake_llm.calls) == 2


@pytest.mark.asyncio
async def test_split_batch_stops_on_failure_and_returns_to_model(
    driver,
    fake_llm,
    tmp_path: Path,
) -> None:
    """拆分执行中途失败应停止后续子步骤，记录现场并返回模型决策。"""
    page_url = (
        "data:text/html;charset=utf-8,"
        "<button onclick=\"this.textContent='should-not-click'\">"
        "click me</button>"
    )
    fake_llm.responses = [
        {
            "action": "batch",
            "steps": [
                {"action": "navigate", "url": page_url},
                {"action": "click", "ref": "e999"},
                {"action": "click", "ref": "e1"},
            ],
        },
        {"action": "finish", "status": "success", "summary": "继续"},
    ]
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=10,
        trace_dir=tmp_path,
    )
    result = await runner.run(goal="拆分失败")
    assert result.status is TaskStatus.SUCCESS
    actions = [step.action.get("action") for step in runner.transcript.steps]
    assert actions == ["navigate", "click", "finish"]
    click_step = runner.transcript.steps[1]
    assert click_step.status == "error"
    assert "批量拆分第 2/3 步" in click_step.message
    assert "click" in click_step.message
    assert await driver.page.locator("button").inner_text() == "click me"
    assert (tmp_path / "screenshots" / "failure_snapshot.png").exists()
    assert (tmp_path / "dom" / "failure_snapshot.html").exists()
    # 失败后下一轮重新请求模型，且上一步结果包含失败摘要。
    assert len(fake_llm.calls) == 2
    assert "批量拆分第 2/3 步" in fake_llm.calls[1][1]


@pytest.mark.asyncio
async def test_invalid_batch_substep_fails_before_any_execution(
    driver,
    fake_llm,
) -> None:
    """子动作非法时整体报错，不执行任何前置子步骤。"""
    fake_llm.responses = [
        {
            "action": "batch",
            "steps": [
                {"action": "navigate", "url": "data:text/html,<div>never</div>"},
                {"action": "click"},
            ],
        },
        {"action": "finish", "status": "success", "summary": "结束"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="非法子步骤")
    assert result.status is TaskStatus.SUCCESS
    assert driver.current_url.startswith("about:")
    assert len(fake_llm.calls) == 2
    retry_prompt = fake_llm.calls[1][1]
    assert "第 2 个子步骤" in retry_prompt
    assert "缺少必填字段 ref" in retry_prompt
