"""原生对话框接受/取消控制集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ElementDescriptor


def _button(ref: str, css_path: str, name: str = "按钮") -> ElementDescriptor:
    return ElementDescriptor(
        ref=ref,
        role="button",
        name=name,
        css_path=css_path,
    )


@pytest.mark.asyncio
async def test_confirm_accept_and_record(driver: PlaywrightDriver) -> None:
    """confirm 默认接受并记录 accepted。"""
    await driver.page.set_content(
        '<button id="btn" onclick="window.__ok = confirm(\'确认删除\')">删除</button>'
    )
    await driver.click(_button("e1", "#btn", "删除"))
    await driver.page.wait_for_timeout(100)
    assert await driver.page.evaluate("window.__ok") is True
    event = driver.dialog_events[-1]
    assert event["type"] == "confirm"
    assert event["message"] == "确认删除"
    assert event["action"] == "accepted"


@pytest.mark.asyncio
async def test_confirm_dismiss(driver: PlaywrightDriver) -> None:
    """dialog_action=dismiss 应取消 confirm。"""
    await driver.page.set_content(
        '<button id="btn" onclick="window.__ok = confirm(\'确认删除\')">删除</button>'
    )
    await driver.click(
        _button("e1", "#btn", "删除"),
        dialog_action="dismiss",
    )
    await driver.page.wait_for_timeout(100)
    assert await driver.page.evaluate("window.__ok") is False
    event = driver.dialog_events[-1]
    assert event["action"] == "dismissed"


@pytest.mark.asyncio
async def test_prompt_accept_with_text_and_dismiss(
    driver: PlaywrightDriver,
) -> None:
    """prompt 可填值接受，也可取消。"""
    await driver.page.set_content(
        '<button id="ask" onclick="window.__name = prompt(\'请输入\', \'默认\')">提问</button>'
    )
    await driver.click(
        _button("e1", "#ask", "提问"),
        dialog_text="新值",
    )
    await driver.page.wait_for_timeout(100)
    assert await driver.page.evaluate("window.__name") == "新值"
    assert driver.dialog_events[-1]["action"] == "accepted"

    await driver.click(
        _button("e1", "#ask", "提问"),
        dialog_action="dismiss",
    )
    await driver.page.wait_for_timeout(100)
    assert await driver.page.evaluate("window.__name") is None
    assert driver.dialog_events[-1]["action"] == "dismissed"


@pytest.mark.asyncio
async def test_alert_auto_accept_and_read(driver: PlaywrightDriver) -> None:
    """alert 自动接受并可通过 read(native_dialogs) 与断言查看。"""
    await driver.page.set_content(
        '<button id="alert" onclick="alert(\'操作成功\')">提示</button>'
    )
    await driver.click(_button("e1", "#alert", "提示"))
    await driver.page.wait_for_timeout(100)
    event = driver.dialog_events[-1]
    assert event["type"] == "alert"
    assert event["message"] == "操作成功"
    assert event["action"] == "accepted"
    assert event["handled"] == "accepted"
    summary = await driver.read(kind="native_dialogs")
    assert "操作成功" in summary
    assert "accepted" in summary


@pytest.mark.asyncio
async def test_no_dialog_does_not_leak_to_next_click(
    driver: PlaywrightDriver,
) -> None:
    """一次未触发对话框的 dismiss 点击不应影响下一次默认接受。"""
    await driver.page.set_content(
        '<button id="plain" onclick="window.__plain = 1">普通</button>'
        '<button id="confirm" onclick="window.__ok = confirm(\'确定?\')">确认</button>'
    )
    await driver.click(
        _button("e1", "#plain", "普通"),
        dialog_action="dismiss",
    )
    await driver.click(_button("e2", "#confirm", "确认"))
    await driver.page.wait_for_timeout(100)
    assert await driver.page.evaluate("window.__ok") is True
    assert driver.dialog_events[-1]["action"] == "accepted"


@pytest.mark.asyncio
async def test_click_sequence_passes_dialog_action(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """click_sequence 中的 click 应传递 dialog_action。"""
    await driver.page.set_content(
        '<button id="first" onclick="window.__ok = confirm(\'删除?\')">一</button>'
        '<button id="second" onclick="window.__after = 1">二</button>'
    )
    snapshot = await driver.snapshot()
    first_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#first"
    )
    second_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#second"
    )
    fake_llm.responses = [
        {
            "action": "click_sequence",
            "steps": [
                {
                    "action": "click",
                    "ref": first_ref,
                    "dialog_action": "dismiss",
                },
                {"action": "click", "ref": second_ref},
            ],
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="连续点击")
    assert result.status == TaskStatus.SUCCESS
    assert await driver.page.evaluate("window.__ok") is False
    assert await driver.page.evaluate("window.__after") == 1
    assert driver.dialog_events[-1]["action"] == "dismissed"


@pytest.mark.asyncio
async def test_batch_passes_dialog_action_and_text(
    driver: PlaywrightDriver,
    fake_llm,
) -> None:
    """batch 中的 click 应继承 dialog_action 与 dialog_text。"""
    await driver.page.set_content(
        '<button id="ask" onclick="window.__name = prompt(\'名字\')">提问</button>'
        '<button id="after" onclick="window.__after = 1">之后</button>'
    )
    snapshot = await driver.snapshot()
    ask_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#ask"
    )
    after_ref = next(
        item.ref for item in snapshot.elements if item.css_path == "#after"
    )
    fake_llm.responses = [
        {
            "action": "batch",
            "steps": [
                {
                    "action": "click",
                    "ref": ask_ref,
                    "dialog_text": "阿特米斯",
                },
                {"action": "click", "ref": after_ref},
            ],
        },
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    runner = FlashRunner(driver=driver, llm=fake_llm, max_steps=3)
    result = await runner.run(goal="批量操作")
    assert result.status == TaskStatus.SUCCESS
    assert await driver.page.evaluate("window.__name") == "阿特米斯"
    assert await driver.page.evaluate("window.__after") == 1
