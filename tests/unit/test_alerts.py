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


@pytest.mark.asyncio
async def test_footer_and_link_noise_is_ignored(driver_page) -> None:
    """页脚链接类名命中 notice 时不应被当成页面提示。"""
    await driver_page.set_content(
        """
        <footer class="yl-footer-wrapper">
          <ul><li><a class="yl-hover-notice">关于优路</a></li></ul>
        </footer>
        <div class="site-header"><span class="notice">导航日志</span></div>
        <div class="alert alert-error">用户名或密码错误</div>
        """
    )
    alerts = await AlertExtractor().extract(driver_page)
    texts = [alert.text for alert in alerts]
    assert texts == ["用户名或密码错误"]


@pytest.mark.asyncio
async def test_alerts_are_capped_per_frame_by_level(driver_page) -> None:
    """每帧提示数量应有上限，且错误级别优先保留。"""
    await driver_page.set_content(
        """
        <div class="alert alert-error">错误一</div>
        <div class="alert alert-error">错误二</div>
        <div class="alert">信息一</div>
        <div class="alert">信息二</div>
        <div class="alert">信息三</div>
        <div class="alert">信息四</div>
        <div class="alert">信息五</div>
        <div class="alert">信息六</div>
        """
    )
    alerts = await AlertExtractor().extract(driver_page)
    assert len(alerts) == 6
    assert [alert.text for alert in alerts[:2]] == ["错误一", "错误二"]
