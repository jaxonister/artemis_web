"""新动作固定脚本回放集成测试。"""

import pytest

from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.runtime.script_runner import ScriptRunner


@pytest.mark.asyncio
async def test_replay_new_actions(
    driver: PlaywrightDriver,
    local_http_server: str,
) -> None:
    """viewport/storage/cookie/drag_xy/key_down/key_up 应可通过回放执行。"""
    steps = [
        {"action": {"action": "navigate", "url": f"{local_http_server}/drag.html"}},
        {"action": {"action": "viewport", "width": 800, "height": 600}},
        {
            "action": {
                "action": "storage",
                "scope": "local",
                "operation": "set",
                "key": "k",
                "value": "v",
            }
        },
        {
            "action": {
                "action": "cookie",
                "operation": "set",
                "name": "sid",
                "value": "1",
                "url": local_http_server,
            }
        },
        {
            "action": {
                "action": "drag_xy",
                "from_x": 120,
                "from_y": 200,
                "to_x": 220,
                "to_y": 200,
                "steps": 3,
                "duration_ms": 30,
            }
        },
        {"action": {"action": "key_down", "key": "Shift"}},
        {"action": {"action": "key_up", "key": "Shift"}},
        {"action": {"action": "finish", "status": "success", "summary": "完成"}},
    ]
    result = await ScriptRunner(driver=driver, steps=steps).run()
    assert result.status == TaskStatus.SUCCESS.value
    assert await driver.page.evaluate("localStorage.getItem('k')") == "v"
    assert await driver.page.evaluate("window.__dragEnd") == 1
    assert driver.page.viewport_size == {"width": 800, "height": 600}
