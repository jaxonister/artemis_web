"""页面快照集成测试。"""

import pytest

from artemis_web.drivers.playwright_driver import PlaywrightDriver


@pytest.mark.asyncio
async def test_snapshot_contains_elements(driver_page) -> None:
    """快照应包含提取后的元素并带有 snapshot_id。"""
    await driver_page.set_content(
        "<button>One</button><input placeholder='姓名'>"
    )
    snapshot = await PlaywrightDriver.from_page(driver_page).snapshot()
    assert {element.name for element in snapshot.elements} >= {"One", "姓名"}
    assert snapshot.snapshot_id
