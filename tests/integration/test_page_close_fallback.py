"""页面自动关闭回退 opener 与多标签页关闭测试。"""

import asyncio
from pathlib import Path

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver


def _popup_page(*, close_delay_ms: int) -> str:
    return f"""<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>弹窗页</title></head>
<body>
  <h1>弹窗页</h1>
  <button>弹窗按钮</button>
  <script>
    setTimeout(() => window.close(), {close_delay_ms});
  </script>
</body>
</html>
"""


async def _prepare_pages(
    driver: PlaywrightDriver,
    tmp_path: Path,
    *,
    close_delay_ms: int,
) -> tuple[str, str]:
    popup_path = tmp_path / f"popup_{close_delay_ms}.html"
    popup_path.write_text(
        _popup_page(close_delay_ms=close_delay_ms),
        encoding="utf-8",
    )
    opener_url = (tmp_path / "opener.html").as_uri()
    popup_url = popup_path.as_uri()
    opener_path = tmp_path / "opener.html"
    opener_path.write_text(
        "<!doctype html><html><head><meta charset='utf-8'>"
        "<title>Opener 页面</title></head><body>"
        "<h1>Opener 页面</h1>"
        "<button id='opener-btn' "
        "onclick=\"window.__clicked = true\">测试按钮</button>"
        "<button id='open-popup-btn' "
        f"onclick=\"window.open('{popup_url}', '_blank')\">"
        "打开弹窗</button>"
        "</body></html>",
        encoding="utf-8",
    )
    opener_url = opener_path.as_uri()
    await driver.page.goto(opener_url)
    await driver.page.click("#open-popup-btn")
    return opener_url, popup_url


async def _wait_for_url(
    driver: PlaywrightDriver,
    expected: str,
    *,
    timeout: float = 5.0,
) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if driver.page.url == expected:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(
        f"等待页面 URL 超时：期望 {expected}，实际 {driver.page.url}"
    )


async def _wait_for_opener_back(
    driver: PlaywrightDriver,
    opener: object,
    *,
    timeout: float = 5.0,
) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if driver._page is opener or driver.page is opener:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("等待弹窗关闭后切回 opener 超时")


@pytest.mark.asyncio
async def test_popup_self_close_after_switch_returns_to_opener(
    driver: PlaywrightDriver,
    tmp_path: Path,
) -> None:
    """弹窗自动切换后自行 window.close()，快照与操作应回到 opener 成功。"""
    opener = driver.page
    opener_url, popup_url = await _prepare_pages(
        driver,
        tmp_path,
        close_delay_ms=900,
    )
    await _wait_for_url(driver, popup_url)
    await _wait_for_opener_back(driver, opener)
    snapshot = await driver.snapshot()
    assert snapshot.url == opener_url
    assert snapshot.title == "Opener 页面"
    button = next(
        element
        for element in snapshot.elements
        if element.css_path == "#opener-btn"
    )
    await driver.click(button, wait_feedback=False)
    assert await driver.page.evaluate("window.__clicked") is True


@pytest.mark.asyncio
async def test_popup_self_close_before_switch_cancels_pending_switch(
    driver: PlaywrightDriver,
    tmp_path: Path,
) -> None:
    """弹窗切换前自行关闭时应作废切换任务并留在 opener。"""
    opener = driver.page
    opener_url, _ = await _prepare_pages(
        driver,
        tmp_path,
        close_delay_ms=50,
    )
    await asyncio.sleep(0.8)
    assert driver.page is opener
    snapshot = await driver.snapshot()
    assert snapshot.url == opener_url
    assert snapshot.title == "Opener 页面"
    assert any(
        element.css_path == "#opener-btn"
        for element in snapshot.elements
    )


@pytest.mark.asyncio
async def test_manual_close_inactive_tab_keeps_current_page(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """手动关闭非活动标签页不应改变当前活动页。"""
    home = driver.page
    await home.goto(f"{local_http_server}/index.html")
    await driver.new_tab(f"{local_http_server}/welcome.html")
    await driver.switch_tab(0)
    await driver.close_tab(1)
    assert driver.page is home
    snapshot = await driver.snapshot()
    assert snapshot.title == "演示站点"
    assert await driver.page.evaluate("document.title") == "演示站点"


@pytest.mark.asyncio
async def test_snapshot_recovers_when_active_page_already_closed(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """当前页对象已 closed 时，快照入口应自动回退到可用页面。"""
    home = driver.page
    home_url = f"{local_http_server}/index.html"
    await home.goto(home_url)
    other = await driver.context.new_page()
    await other.set_content("<p>临时页</p>")
    await other.close()
    driver._page = other
    snapshot = await driver.snapshot()
    assert snapshot.url == home_url
    assert snapshot.title == "演示站点"


@pytest.mark.asyncio
async def test_snapshot_retries_once_on_target_closed_race(
    driver: PlaywrightDriver,
    local_http_server: str,
    monkeypatch,
) -> None:
    """快照遭遇 Target closed 竞态时应切回可用页面并重试一次。"""
    from playwright.async_api import Error as PlaywrightError

    home = driver.page
    home_url = f"{local_http_server}/index.html"
    await home.goto(home_url)
    other = await driver.context.new_page()
    await other.set_content("<p>临时页</p>")
    await other.close()
    driver._page = other
    original_build = driver._build_snapshot
    attempts = {"count": 0}

    async def flaky_build(*, screenshot: bool = False, deadline=None):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise PlaywrightError("Target closed")
        return await original_build(
            screenshot=screenshot,
            deadline=deadline,
        )

    monkeypatch.setattr(driver, "_build_snapshot", flaky_build)
    snapshot = await driver.snapshot()
    assert attempts["count"] == 2
    assert snapshot.url == home_url
    assert snapshot.title == "演示站点"


@pytest.mark.asyncio
async def test_close_all_pages_reports_no_available_page(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """全部页面关闭后视为无可用页面，快照返回明确错误。"""
    home = driver.page
    await home.goto(f"{local_http_server}/index.html")
    other = await driver.context.new_page()
    await other.set_content("<p>临时页</p>")
    await home.close()
    await other.close()
    assert driver._page is None
    with pytest.raises(RuntimeError, match="所有页面均已关闭"):
        _ = driver.page
    with pytest.raises(RuntimeError, match="所有页面均已关闭"):
        await driver.snapshot()
