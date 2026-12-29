"""视口配置与 viewport 动作集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.settings import settings
from artemis_web.constants import TaskStatus
from artemis_web.drivers.factory import create_driver
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor


def _descriptor(css_path: str, name: str) -> ElementDescriptor:
    return ElementDescriptor(
        ref="e1",
        role="button",
        name=name,
        css_path=css_path,
    )


@pytest.mark.asyncio
async def test_startup_viewport_uses_config(monkeypatch) -> None:
    """驱动启动应使用配置的视口尺寸。"""
    monkeypatch.setattr(settings, "BROWSER_VIEWPORT_WIDTH", 1024)
    monkeypatch.setattr(settings, "BROWSER_VIEWPORT_HEIGHT", 640)
    driver = create_driver(settings=settings)
    await driver.launch()
    try:
        assert driver.page.viewport_size == {"width": 1024, "height": 640}
        snapshot = await driver.snapshot()
        assert snapshot.width == 1024
        assert snapshot.height == 640
    finally:
        await driver.close()


@pytest.mark.asyncio
async def test_runtime_viewport_changes_visibility(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """viewport 动作应改变页面视口、快照元数据与响应式可见性。"""
    await driver.page.goto(f"{local_http_server}/viewport.html")
    desktop = _descriptor("#desktop", "桌面内容")
    mobile = _descriptor("#mobile", "移动内容")
    assert await driver.is_visible(desktop) is True
    assert await driver.is_visible(mobile) is False

    await driver.set_viewport(width=390, height=844)
    assert driver.page.viewport_size == {"width": 390, "height": 844}
    assert driver.viewport_size == {"width": 390, "height": 844}
    snapshot = await driver.snapshot()
    assert snapshot.width == 390
    assert snapshot.height == 844
    assert await driver.is_visible(desktop) is False
    assert await driver.is_visible(mobile) is True


@pytest.mark.asyncio
async def test_runner_viewport_action(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """runner 应分发 viewport 动作并记录步骤消息。"""
    fake_llm.responses = [
        {"action": "navigate", "url": f"{local_http_server}/viewport.html"},
        {"action": "viewport", "width": 390, "height": 844},
        {"action": "finish", "status": "success", "summary": "视口调整完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="切换移动端视口")
    assert result.status == TaskStatus.SUCCESS
    assert driver.page.viewport_size == {"width": 390, "height": 844}
    assert "390x844" in runner.transcript.steps[1].message
    assert runner.transcript.steps[1].action["action"] == "viewport"


@pytest.mark.asyncio
async def test_expired_coordinate_rejected_after_viewport_shrink(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """缩小视口后，视口外坐标点击应被拒绝。"""
    await driver.page.goto(f"{local_http_server}/viewport.html")
    await driver.set_viewport(width=390, height=300)
    with pytest.raises(Exception) as exc_info:
        await driver.click_xy(600, 100)
    assert "坐标越界" in str(exc_info.value)


@pytest.mark.asyncio
async def test_runner_assert_hidden_after_shrinking_viewport(
    driver: PlaywrightDriver,
    local_http_server: str,
    fake_llm,
) -> None:
    """缩小视口后应能用原 ref 断言响应式隐藏元素。"""
    from artemis_web.agents.flash.runner import FlashRunner
    from artemis_web.constants import TaskStatus

    await driver.page.goto(f"{local_http_server}/viewport.html")
    snapshot = await driver.snapshot()
    desktop_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#desktop"
    )
    fake_llm.responses = [
        {"action": "viewport", "width": 390, "height": 844},
        {
            "action": "assert",
            "kind": "hidden",
            "ref": desktop_ref,
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=5)
    result = await runner.run(goal="小屏隐藏断言")
    assert result.status == TaskStatus.SUCCESS
    assertion = next(
        step.assertion
        for step in runner.transcript.steps
        if step.assertion is not None
    )
    assert assertion["status"] == "passed"
