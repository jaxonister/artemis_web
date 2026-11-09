"""页面级断言集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_alert_contains_assertion(driver, fake_llm) -> None:
    """alert_contains 应记录 passed。"""
    await driver.page.set_content(
        '<div class="alert alert-error">用户名或密码错误</div>'
    )
    fake_llm.responses = [
        {"action": "assert", "kind": "alert_contains", "value": "密码错误"},
        {"action": "finish", "status": "failed", "summary": "登录失败"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="检查登录")
    assert result.status == TaskStatus.FAILED
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "passed"


@pytest.mark.asyncio
async def test_no_error_alert_fails_when_error_present(
    driver,
    fake_llm,
) -> None:
    """存在错误提示时 no_error_alert 应记录 failed。"""
    await driver.page.set_content(
        '<div class="alert alert-error">用户名或密码错误</div>'
    )
    fake_llm.responses = [
        {"action": "assert", "kind": "no_error_alert"},
        {"action": "finish", "status": "failed", "summary": "登录失败"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    await runner.run(goal="检查登录")
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "failed"


@pytest.mark.asyncio
async def test_page_text_contains_assertion(driver, fake_llm) -> None:
    """page_text_contains 应能断言页面正文。"""
    await driver.page.set_content("<p>欢迎回来</p>")
    fake_llm.responses = [
        {
            "action": "assert",
            "kind": "page_text_contains",
            "value": "欢迎回来",
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="检查页面")
    assert result.status == TaskStatus.SUCCESS
    assertion = runner.transcript.steps[0].assertion
    assert assertion is not None
    assert assertion["status"] == "passed"
