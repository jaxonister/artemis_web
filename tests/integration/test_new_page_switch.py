"""新标签页切换与快照一致性测试。"""

import asyncio
from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"

POPUP_PAGE = """
<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>弹窗目标页</title></head>
<body><h1>弹窗目标页</h1><button>目标按钮</button></body>
</html>
"""


async def _write_popup_fixture(tmp_path: Path) -> Path:
    popup_path = tmp_path / "popup_target.html"
    popup_path.write_text(POPUP_PAGE, encoding="utf-8")
    return popup_path


async def _open_popup(page, popup_path: Path) -> None:
    await page.set_content(
        "<button id='opener' onclick=\"window.open('"
        f"{popup_path.as_uri()}"
        "', '_blank')\">打开新窗口</button>"
    )
    await page.click("#opener")


@pytest.mark.asyncio
async def test_snapshot_keeps_page_when_switched_during_settle(
    driver: PlaywrightDriver,
    monkeypatch,
) -> None:
    """稳定等待期间切换了页面，快照仍锁定原页面抽取。"""
    home = driver.page
    await home.goto((FIXTURES / "index.html").as_uri())
    other = await driver.context.new_page()

    async def fake_wait(page, **kwargs):  # noqa: ANN001, ARG001
        driver._page = other
        return True

    monkeypatch.setattr(
        "artemis_web.drivers.playwright_driver.wait_for_dom_stable",
        fake_wait,
    )
    snapshot = await driver.snapshot()
    assert snapshot.title == "演示站点"
    assert any(
        element.name == "登录" for element in snapshot.elements
    )


@pytest.mark.asyncio
async def test_new_page_switches_after_load(
    driver: PlaywrightDriver,
    tmp_path: Path,
) -> None:
    """新标签页加载完成后应自动切换。"""
    popup_path = await _write_popup_fixture(tmp_path)
    await driver.page.goto((FIXTURES / "index.html").as_uri())
    await _open_popup(driver.page, popup_path)
    for _ in range(50):
        if driver.page.url == popup_path.as_uri():
            break
        await asyncio.sleep(0.1)
    assert driver.page.url == popup_path.as_uri()


@pytest.mark.asyncio
async def test_new_page_switch_can_be_disabled(
    driver: PlaywrightDriver,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """关闭开关后新标签页只记录，不切换当前页。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE",
        False,
    )
    popup_path = await _write_popup_fixture(tmp_path)
    home = driver.page
    await home.goto((FIXTURES / "index.html").as_uri())
    await _open_popup(home, popup_path)
    await asyncio.sleep(0.5)
    assert driver.page is home
