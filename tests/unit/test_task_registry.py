"""任务注册表与人机协同单元测试。"""

from pathlib import Path

import pytest

from artemis_web.runtime.human_handoff import HumanHandoff
from artemis_web.runtime.sessions import resolve_browser_options
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_registry_starts_and_reports_status(tmp_path, fake_llm) -> None:
    """启动任务后应能查询到最终状态。"""
    store = TraceStore(tmp_path)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="打开页面",
        filter_js=None,
        human_takeover=False,
        llm=fake_llm,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] in {"success", "failed"}
    assert status["task_id"] == task_id


def test_human_takeover_forces_headed() -> None:
    """人工接管必须强制有头浏览器。"""
    options = resolve_browser_options(headless=True, human_takeover=True)
    assert options["headless"] is False


def test_human_takeover_keeps_headless_when_not_needed() -> None:
    """未开启接管时保持配置的无头模式。"""
    options = resolve_browser_options(headless=True, human_takeover=False)
    assert options["headless"] is True


@pytest.mark.asyncio
async def test_missing_filter_js_fails_task(tmp_path, fake_llm) -> None:
    """过滤器文件不存在时任务应失败并给出 filter_js_error。"""
    store = TraceStore(tmp_path)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="x",
        filter_js="./definitely_missing_filter.js",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "filter_js_error"


@pytest.mark.asyncio
async def test_filter_failure_maps_error_code(tmp_path, fake_llm) -> None:
    """过滤器返回空数组时任务失败并映射 filter_js_error。"""
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": (FIXTURES / "login.html").as_uri(),
        }
    ]
    store = TraceStore(tmp_path)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="打开登录页",
        filter_js="(elements) => []",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "filter_js_error"


@pytest.mark.asyncio
async def test_human_handoff_times_out(tmp_path) -> None:
    """人工等待必须有上限，超时后任务失败。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    handoff = HumanHandoff(store=store)
    with pytest.raises(TimeoutError):
        await handoff.wait_for_human(
            task_id=task_id,
            message="需要验证码",
            timeout_seconds=0.1,
        )
    assert store.read_status(task_id)["status"] == "failed"
