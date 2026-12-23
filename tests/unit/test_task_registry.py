"""任务注册表与人机协同单元测试。"""

import asyncio
import time
from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.runtime.human_handoff import HumanHandoff
from artemis_web.runtime.sessions import resolve_browser_options
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


class SlowLlm:
    """用于验证任务硬超时的假模型。"""

    async def complete_json(self, **kwargs) -> dict:
        await asyncio.sleep(10)
        return {"action": "finish", "status": "success", "summary": "ok"}


@pytest.mark.asyncio
async def test_task_hard_timeout_returns_failed(
    tmp_path,
    monkeypatch,
) -> None:
    """单步卡住时也必须在任务超时后结束，不能无限挂起。"""
    monkeypatch.setattr(settings, "TASK_TIMEOUT_SECONDS", 1)
    monkeypatch.setattr(
        "artemis_web.runtime.task_registry.DEFAULT_TASK_TIMEOUT_GRACE_SECONDS",
        0.2,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return PlaywrightDriver(headless=True, timeout_ms=3000)

    registry = TaskRegistry(store=TraceStore(tmp_path / "traces"))
    started = time.monotonic()
    task_id = await registry.start(
        goal="x",
        human_takeover=False,
        llm=SlowLlm(),
        driver_factory=factory,
        headless=True,
    )
    await registry.wait(task_id)
    elapsed = time.monotonic() - started
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "timeout"
    assert elapsed < 5


@pytest.mark.asyncio
async def test_registry_starts_and_reports_status(tmp_path, fake_llm) -> None:
    """启动任务后应能查询到最终状态。"""
    store = TraceStore(tmp_path)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="打开页面",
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
async def test_missing_custom_js_fails_task(
    tmp_path,
    fake_llm,
    monkeypatch,
) -> None:
    """自定义 JS 文件不存在时任务应失败并给出 custom_js_error。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_ENABLED",
        True,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_DIR",
        tmp_path,
    )
    store = TraceStore(tmp_path / "traces")
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="x",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "custom_js_error"


@pytest.mark.asyncio
async def test_custom_js_empty_fails_task(
    tmp_path,
    fake_llm,
    monkeypatch,
) -> None:
    """自定义 JS 返回空数组时任务失败并映射 custom_js_error。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_ENABLED",
        True,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_DIR",
        tmp_path,
    )
    (tmp_path / "custom_extractor.js").write_text(
        "() => []",
        encoding="utf-8",
    )
    fake_llm.responses = [
        {
            "action": "navigate",
            "url": "data:text/html,<div>页面内容</div>",
        }
    ]
    store = TraceStore(tmp_path / "traces")
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="打开登录页",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "custom_js_error"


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
