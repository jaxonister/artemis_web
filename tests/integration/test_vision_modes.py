"""视觉模式与坐标兜底集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus


@pytest.mark.asyncio
async def test_off_mode_attaches_no_image(driver, fake_llm) -> None:
    """off 模式不应附带图片。"""
    await driver.page.set_content("<button>完成</button>")
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "ok"}
    ]
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=2,
        vision_mode="off",
    )
    await runner.run(goal="完成")
    assert fake_llm.image_calls[0] == []


@pytest.mark.asyncio
async def test_always_mode_attaches_image(driver, fake_llm) -> None:
    """always 模式每轮都应附带当前截图。"""
    await driver.page.set_content("<button>完成</button>")
    fake_llm.responses = [
        {"action": "finish", "status": "success", "summary": "ok"}
    ]
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=2,
        vision_mode="always",
    )
    await runner.run(goal="完成")
    assert fake_llm.image_calls[0]
    assert isinstance(fake_llm.image_calls[0][0], str)


@pytest.mark.asyncio
async def test_on_demand_attaches_after_covered(
    driver,
    fake_llm,
) -> None:
    """on_demand 模式在 covered 后的下一步附带图片。"""
    await driver.page.set_content(
        '<button id="bg" onclick="window.__bg=1">背景按钮</button>'
        '<div class="modal-outer-container" '
        'style="position:fixed;inset:0;background:rgba(0,0,0,.4);'
        'z-index:999;display:flex;align-items:center;'
        'justify-content:center">'
        "<div><h2>弹窗</h2><p>请先关闭</p></div></div>"
    )
    fake_llm.responses = [
        {"action": "click", "ref": "e1"},
        {"action": "finish", "status": "failed", "summary": "被遮挡"},
    ]
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=3,
        vision_mode="on_demand",
    )
    result = await runner.run(goal="点击背景按钮")
    assert result.status == TaskStatus.FAILED
    assert fake_llm.image_calls[1]


@pytest.mark.asyncio
async def test_click_xy_action(driver, fake_llm) -> None:
    """click_xy 应点击指定视口坐标。"""
    await driver.page.set_content(
        '<button onclick="window.__clicked=1" '
        'style="position:absolute;left:100px;top:100px;'
        'width:100px;height:40px">X</button>'
    )
    fake_llm.responses = [
        {"action": "click_xy", "x": 150, "y": 120},
        {"action": "finish", "status": "success", "summary": "ok"},
    ]
    runner = FlashRunner(
        driver=driver,
        llm=fake_llm,
        max_steps=3,
        vision_mode="always",
    )
    await runner.run(goal="点击坐标")
    assert await driver.page.evaluate("window.__clicked") == 1
