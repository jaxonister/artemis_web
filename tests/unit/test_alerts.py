"""页面提示提取单元测试。"""

from pathlib import Path

import pytest

from artemis_web.perception.alerts import AlertExtractor

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_extract_visible_alert(driver_page) -> None:
    """应提取可见错误提示及其级别。"""
    await driver_page.goto((FIXTURES / "alert.html").as_uri())
    alerts = await AlertExtractor().extract(driver_page)
    assert any(alert.text == "用户名或密码错误" for alert in alerts)
    assert any(alert.level == "error" for alert in alerts)


@pytest.mark.asyncio
async def test_hidden_and_empty_alerts_are_ignored(driver_page) -> None:
    """隐藏和空文本提示应被忽略。"""
    await driver_page.set_content(
        '<div class="alert" style="display:none">隐藏提示</div>'
        '<div class="alert"></div>'
    )
    assert await AlertExtractor().extract(driver_page) == []


@pytest.mark.asyncio
async def test_duplicate_alert_text_is_deduped(driver_page) -> None:
    """相同文本的提示只保留一条。"""
    await driver_page.set_content(
        '<div class="alert alert-error">重复提示</div>'
        '<div class="toast">重复提示</div>'
    )
    alerts = await AlertExtractor().extract(driver_page)
    assert len(
        [alert for alert in alerts if alert.text == "重复提示"]
    ) == 1
