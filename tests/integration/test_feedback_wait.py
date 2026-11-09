"""提交后反馈等待集成测试。"""

from pathlib import Path

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.perception.extractor import DomExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_click_waits_for_delayed_alert(
    driver_page,
    monkeypatch,
) -> None:
    """点击后应等待延迟出现的提示。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS",
        1000,
    )
    await driver_page.goto((FIXTURES / "alert_delayed.html").as_uri())
    elements = await DomExtractor().extract(driver_page)
    button = next(
        element for element in elements if element.name == "提交"
    )
    driver = PlaywrightDriver.from_page(driver_page)
    await driver.click(button)
    assert any(
        "用户名或密码错误" in alert.text
        for alert in driver.last_alerts
    )


@pytest.mark.asyncio
async def test_runner_appends_alert_to_step_message(
    driver,
    fake_llm,
) -> None:
    """步骤结果应包含页面提示。"""
    await driver.page.set_content(
        '<button id="submit">提交</button>'
        "<script>"
        'document.querySelector("#submit").onclick = () => {'
        "setTimeout(() => {"
        'const node = document.createElement("div");'
        'node.className = "alert alert-error";'
        'node.textContent = "用户名或密码错误";'
        "document.body.appendChild(node);"
        "}, 100);"
        "};"
        "</script>"
    )
    fake_llm.responses = [
        {"action": "click", "ref": "e1"},
        {"action": "finish", "status": "failed", "summary": "登录失败"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    await runner.run(goal="提交并检查结果")
    first_step = runner.transcript.steps[0]
    assert "页面提示" in first_step.message
    assert "用户名或密码错误" in first_step.message
