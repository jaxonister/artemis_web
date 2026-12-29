"""登录态 storage_state 加载与保存集成测试。"""

import json
from pathlib import Path

import pytest

from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore


@pytest.mark.asyncio
async def test_save_and_load_storage_state(
    local_http_server: str,
    tmp_path: Path,
) -> None:
    """保存 cookie/localStorage 后，新 driver 加载即可直接处于登录态。"""
    state_path = tmp_path / "nested" / "auth.json"
    driver = PlaywrightDriver(
        headless=True,
        timeout_ms=5000,
        save_storage_state=state_path,
    )
    await driver.launch()
    try:
        await driver.page.goto(f"{local_http_server}/welcome.html")
        await driver.cookie(
            operation="set",
            name="sid",
            value="secret-cookie",
            url=local_http_server,
        )
        await driver.storage(
            scope="local",
            operation="set",
            key="token",
            value="local-token",
        )
    finally:
        await driver.close()
    assert state_path.is_file()
    state = json.loads(state_path.read_text(encoding="utf-8"))
    assert any(
        cookie["name"] == "sid" for cookie in state.get("cookies", [])
    )
    origins = state.get("origins", [])
    assert any(
        item.get("localStorage")
        and any(
            pair.get("name") == "token"
            and pair.get("value") == "local-token"
            for pair in item["localStorage"]
        )
        for item in origins
    )

    restored = PlaywrightDriver(
        headless=True,
        timeout_ms=5000,
        storage_state=state_path,
    )
    await restored.launch()
    try:
        await restored.page.goto(f"{local_http_server}/welcome.html")
        assert (
            await restored.storage(
                scope="local",
                operation="get",
                key="token",
            )
            == "local-token"
        )
        summary = json.loads(await restored.cookie(operation="list"))
        sid = next(cookie for cookie in summary if cookie["name"] == "sid")
        assert sid["value"] == "***"
        values = await restored.context.cookies()
        assert any(
            cookie["name"] == "sid" and cookie["value"] == "secret-cookie"
            for cookie in values
        )
    finally:
        await restored.close()


@pytest.mark.asyncio
async def test_missing_storage_state_raises_clear_error(
    tmp_path: Path,
) -> None:
    """storage_state 文件不存在时启动应报清晰错误。"""
    missing = tmp_path / "missing_state.json"
    driver = PlaywrightDriver(
        headless=True,
        timeout_ms=5000,
        storage_state=missing,
    )
    with pytest.raises(FileNotFoundError) as exc_info:
        await driver.launch()
    assert str(missing) in str(exc_info.value)


@pytest.mark.asyncio
async def test_registry_wires_storage_state_paths(
    local_http_server: str,
    tmp_path: Path,
    fake_llm,
) -> None:
    """TaskRegistry 应把保存路径传递到 driver 并在关闭时写出文件。"""
    state_path = tmp_path / "registry" / "state.json"
    fake_llm.responses = [
        {"action": "navigate", "url": f"{local_http_server}/welcome.html"},
        {"action": "finish", "status": "success", "summary": "完成"},
    ]
    registry = TaskRegistry(store=TraceStore(tmp_path / "traces"))
    task_id = await registry.start(
        goal="打开欢迎页",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
        save_storage_state=state_path,
    )
    await registry.wait(task_id)
    assert registry.get(task_id)["status"] == TaskStatus.SUCCESS.value
    assert state_path.is_file()
