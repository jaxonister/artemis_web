"""P2 动作固定脚本回放集成测试。"""

import pytest

from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.runtime.script_runner import ScriptRunner


@pytest.mark.asyncio
async def test_replay_clipboard_and_choose_actions(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """clipboard 与 choose 应可通过固定脚本回放执行。"""
    steps = [
        {
            "action": {
                "action": "navigate",
                "url": f"{local_http_server}/clipboard.html",
            }
        },
        {
            "action": {
                "action": "clipboard",
                "operation": "write",
                "text": "replay文本",
            }
        },
        {"action": {"action": "clipboard", "operation": "read"}},
        {
            "action": {
                "action": "navigate",
                "url": f"{local_http_server}/choose.html",
            }
        },
        {
            "action": {
                "action": "choose",
                "ref": "e1",
                "option": "上海",
                "exact": True,
            },
            "target": {
                "ref": "e1",
                "role": "combobox",
                "name": "城市选择",
                "tag": "button",
                "css_path": "#city-trigger",
            },
        },
        {
            "action": {
                "action": "choose",
                "ref": "e2",
                "index": 1,
            },
            "target": {
                "ref": "e2",
                "role": "button",
                "name": "部门选择",
                "tag": "button",
                "css_path": "#dept-trigger",
            },
        },
        {
            "action": {
                "action": "finish",
                "status": "success",
                "summary": "完成",
            }
        },
    ]
    result = await ScriptRunner(driver=driver, steps=steps).run()
    assert result.status == TaskStatus.SUCCESS.value
    assert await driver.page.evaluate("window.__selectedCity") == "上海"
    assert await driver.page.evaluate("window.__selectedDept") == "产品部"
    assert await driver.clipboard(operation="read") == "replay文本"


@pytest.mark.asyncio
async def test_replay_date_actions(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """date 应可通过固定脚本回放执行。"""
    steps = [
        {
            "action": {
                "action": "navigate",
                "url": f"{local_http_server}/date.html",
            }
        },
        {
            "action": {
                "action": "date",
                "ref": "e1",
                "value": "2026-12-24",
            },
            "target": {
                "ref": "e1",
                "role": "textbox",
                "name": "原生日期",
                "tag": "input",
                "type": "date",
                "css_path": "#native-date",
            },
        },
        {
            "action": {
                "action": "date",
                "ref": "e2",
                "value": "2026-12-23",
            },
            "target": {
                "ref": "e2",
                "role": "button",
                "name": "自定义日期",
                "tag": "button",
                "css_path": "#custom-trigger",
            },
        },
        {
            "action": {
                "action": "finish",
                "status": "success",
                "summary": "完成",
            }
        },
    ]
    result = await ScriptRunner(driver=driver, steps=steps).run()
    assert result.status == TaskStatus.SUCCESS.value
    assert await driver.page.input_value("#native-date") == "2026-12-24"
    assert (
        await driver.page.evaluate("window.__selectedCustomDate")
        == "2026-12-23"
    )
