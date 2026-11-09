"""验证系统不会因为页面提示自动改判任务状态。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_alert_does_not_auto_fail_success(driver, fake_llm) -> None:
    """页面出现任意提示时，状态仍由模型 finish 决定。"""
    await driver.page.set_content(
        '<div class="alert alert-error">任意提示</div>'
        "<button>继续</button>"
    )
    fake_llm.responses = [
        {
            "action": "finish",
            "status": "success",
            "summary": "按用户目标完成",
        },
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=2)
    result = await runner.run(goal="继续")
    assert result.status == TaskStatus.SUCCESS
