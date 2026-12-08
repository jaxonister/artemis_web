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


@pytest.mark.asyncio
async def test_snapshot_waits_for_page_ready(driver, monkeypatch) -> None:
    """快照前应等待页面离开 loading 状态。"""
    calls: list[object] = []

    async def fake_ready(page) -> None:
        calls.append(page)

    monkeypatch.setattr(driver, "_wait_for_page_ready", fake_ready)
    await driver.page.set_content("<button>One</button>")
    await driver.snapshot()
    assert calls == [driver.page]


@pytest.mark.asyncio
async def test_ref_is_reused_for_unchanged_element(driver) -> None:
    """页面局部变化时，未变化元素的 ref 应保持不变。"""
    await driver.page.set_content(
        "<button id='keep'>保持</button><p id='dynamic'>A</p>"
    )
    first = await driver.snapshot()
    keep_first = next(
        element.ref for element in first.elements if element.name == "保持"
    )
    dynamic_first = next(
        element.ref for element in first.elements if element.name == "A"
    )

    await driver.page.evaluate(
        "document.getElementById('dynamic').textContent = 'B'"
    )
    second = await driver.snapshot()
    keep_second = next(
        element.ref for element in second.elements if element.name == "保持"
    )
    dynamic_second = next(
        element.ref for element in second.elements if element.name == "B"
    )

    assert keep_second == keep_first
    assert dynamic_second != dynamic_first
