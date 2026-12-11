"""固定脚本回放集成测试。"""

from pathlib import Path

import pytest

from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.runtime.script_runner import (
    ScriptRunner,
    load_replay_steps,
)
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_replay_successful_login_trace(tmp_path, fake_llm) -> None:
    """成功 trace 应能在不调用模型的情况下回放。"""
    fake_llm.responses = [
        {"action": "navigate", "url": (FIXTURES / "login.html").as_uri()},
        {"action": "fill", "ref": "e1", "text": "admin"},
        {"action": "fill", "ref": "e2", "text": "123456"},
        {"action": "click", "ref": "e3"},
        {"action": "finish", "status": "success", "summary": "登录成功"},
    ]
    store = TraceStore(tmp_path / "traces")
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="登录",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
        max_steps=10,
    )
    await registry.wait(task_id)
    task_dir = store.task_dir(task_id)
    steps = load_replay_steps(task_dir)
    assert steps

    driver = PlaywrightDriver(
        engine="chromium",
        headless=True,
        timeout_ms=5000,
    )
    await driver.launch()
    try:
        result = await ScriptRunner(
            driver=driver,
            steps=steps,
            task_id=f"{task_id}-replay",
            trace_dir=task_dir / "replay",
        ).run()
        assert result.status == TaskStatus.SUCCESS.value
        assert "welcome" in driver.current_url
    finally:
        await driver.close()
