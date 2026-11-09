"""旧 ref 失效回归测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_old_ref_is_rejected(driver, fake_llm) -> None:
    """跨快照复用旧 ref 必须返回 stale_ref，不能误点新元素。"""
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": "data:text/html,<button>One</button>",
        },
        {"action": "click", "ref": "e1"},
        {
            "action": "navigate",
            "url": "data:text/html,<button>Two</button>",
        },
        {"action": "click", "ref": "e1"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="验证旧 ref")
    assert result.status == TaskStatus.SUCCESS
    messages = [step.message for step in runner.transcript.steps]
    assert any("stale_ref" in message for message in messages)
