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
    fake_llm.responses = [{"action": "read", "kind": "text"}] * 4
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=10)
    result = await runner.run(goal="无进展")
    assert result.status == TaskStatus.FAILED
    assert "无进展" in result.summary
    assert result.steps < 10
