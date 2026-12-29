"""批量动作执行测试。"""

from pathlib import Path

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_batch_executes_multiple_steps_in_one_call(
    driver,
    fake_llm,
) -> None:
    """一次 batch 应完成填写、勾选与点击。"""
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": (FIXTURES / "login.html").as_uri(),
        },
        {
            "action": "batch",
            "steps": [
                {"action": "fill", "ref": "e1", "text": "admin"},
                {"action": "fill", "ref": "e2", "text": "123456"},
                {"action": "click", "ref": "e3"},
            ],
        },
        {
            "action": "finish",
            "status": "success",
            "summary": "批量登录完成",
        },
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="批量登录")
    assert result.status == TaskStatus.SUCCESS
    batch_step = next(
        step
        for step in runner.transcript.steps
        if step.action.get("action") == "batch"
    )
    assert len(batch_step.targets) == 3
    assert len(batch_step.action["steps"]) == 3
    assert "welcome" in driver.current_url


@pytest.mark.asyncio
async def test_batch_aborts_on_failed_sub_step(driver, fake_llm) -> None:
    """子步骤失败应中止并报告失败序号。"""
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": (FIXTURES / "login.html").as_uri(),
        },
        {
            "action": "batch",
            "steps": [
                {"action": "fill", "ref": "e1", "text": "admin"},
                {"action": "click", "ref": "e999"},
            ],
        },
        {
            "action": "finish",
            "status": "success",
            "summary": "结束",
        },
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="批量失败")
    assert result.status == TaskStatus.SUCCESS
    batch_step = next(
        step
        for step in runner.transcript.steps
        if step.action.get("action") == "batch"
    )
    assert "第 2 步" in batch_step.message


@pytest.mark.asyncio
async def test_batch_select_non_native_includes_choose_hint(
    driver,
    fake_llm,
) -> None:
    """batch 中的 select 作用于非原生元素时也应追加 choose 提示。"""
    driver._action_timeout_ms = 500
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": (
                "data:text/html,<div id='combo' role='combobox' "
                "aria-label='%E8%87%AA%E5%AE%9A%E4%B9%89%E4%B8%8B%E6%8B%89'>"
                "%E8%AF%B7%E9%80%89%E6%8B%A9</div>"
                "<div role='option'>%E9%80%89%E9%A1%B9%E4%B8%80</div>"
            ),
        },
        {
            "action": "batch",
            "steps": [
                {
                    "action": "select",
                    "ref": "e1",
                    "by": "label",
                    "label": "选项一",
                },
            ],
        },
        {
            "action": "finish",
            "status": "success",
            "summary": "结束",
        },
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="批量选择非原生下拉")
    assert result.status == TaskStatus.SUCCESS
    batch_step = next(
        step
        for step in runner.transcript.steps
        if step.action.get("action") == "batch"
    )
    assert "目标元素不是原生 <select>" in batch_step.message
    assert "choose" in batch_step.message
