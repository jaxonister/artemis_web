"""任务注册表与人机协同单元测试。"""

import asyncio
import json
import time
from pathlib import Path

import pytest

from artemis_web.config.settings import settings
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import PageSnapshot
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


class FakePlaywrightDriver(PlaywrightDriver):
    """可控制关闭时机的假驱动，用于验证终态写入顺序。"""

    def __init__(
        self,
        *,
        close_started: asyncio.Event,
        allow_close: asyncio.Event,
        snapshot_started: asyncio.Event | None = None,
        task_dir: Path | None = None,
        close_error: Exception | None = None,
    ) -> None:
        super().__init__(headless=True)
        self._close_started = close_started
        self._allow_close = allow_close
        self._snapshot_started = snapshot_started
        self._task_dir = task_dir
        self._close_error = close_error
        self.close_calls = 0

    async def launch(self) -> None:
        return None

    async def snapshot(
        self,
        *,
        screenshot: bool = False,
        deadline: float | None = None,
    ) -> PageSnapshot:
        if self._snapshot_started is not None:
            self._snapshot_started.set()
        return PageSnapshot(
            url="https://example.test/",
            title="Demo",
            width=1280,
            height=800,
        )

    @property
    def current_url(self) -> str:
        return "https://example.test/"

    async def capture_screenshot_base64(self) -> str:
        return ""

    async def close(self) -> None:
        self.close_calls += 1
        if self._task_dir is not None:
            video_dir = self._task_dir / "playwright" / "video"
            video_dir.mkdir(parents=True, exist_ok=True)
            (video_dir / "page.webm").write_bytes(b"video")
            (self._task_dir / "playwright" / "videos.json").write_text(
                json.dumps(
                    {
                        "videos": [
                            {
                                "file": "video/page.webm",
                                "url": "https://example.test/",
                                "is_active": True,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
        self._close_started.set()
        await self._allow_close.wait()
        if self._close_error is not None:
            raise self._close_error


class FinishLlm:
    """第一步直接返回 finish(success)。"""

    async def complete_json(self, **kwargs) -> dict:
        return {"action": "finish", "status": "success", "summary": "完成"}


class HangingLlm:
    """模型调用挂起，等待任务被取消。"""

    async def complete_json(self, **kwargs) -> dict:
        await asyncio.sleep(30)
        return {"action": "finish", "status": "success", "summary": "完成"}


class RaisingLlm:
    """模型调用抛出异常。"""

    async def complete_json(self, **kwargs) -> dict:
        raise RuntimeError("模型异常")


@pytest.mark.asyncio
async def test_terminal_status_written_after_driver_close(tmp_path) -> None:
    """驱动关闭未完成前 status.json 不得暴露终态，关闭后再写终态。"""
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    driver = FakePlaywrightDriver(
        close_started=close_started,
        allow_close=allow_close,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return driver

    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="终态顺序",
        human_takeover=False,
        llm=FinishLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(close_started.wait(), timeout=5)
    await asyncio.sleep(0.05)
    assert registry.get(task_id)["status"] not in {
        "success",
        "failed",
        "stopped",
    }
    allow_close.set()
    await asyncio.wait_for(registry.wait(task_id), timeout=5)
    assert driver.close_calls == 1
    status = registry.get(task_id)
    assert status["status"] == "success"
    task_dir = store.task_dir(task_id)
    for name in (
        "status.json",
        "trace.json",
        "report.html",
        "report.md",
        "report.json",
    ):
        assert (task_dir / name).exists(), name


@pytest.mark.asyncio
async def test_video_manifest_written_before_terminal_status(
    tmp_path,
) -> None:
    """录屏清单在 close 中写完且终态尚未暴露，随后报告引用该视频。"""
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    driver: FakePlaywrightDriver

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        nonlocal driver
        driver = FakePlaywrightDriver(
            close_started=close_started,
            allow_close=allow_close,
            task_dir=store.task_dir(task_id),
        )
        return driver

    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="录屏清单时机",
        human_takeover=False,
        llm=FinishLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(close_started.wait(), timeout=5)
    task_dir = store.task_dir(task_id)
    assert (task_dir / "playwright" / "videos.json").exists()
    assert (task_dir / "playwright" / "video" / "page.webm").exists()
    assert registry.get(task_id)["status"] not in {
        "success",
        "failed",
        "stopped",
    }
    allow_close.set()
    await asyncio.wait_for(registry.wait(task_id), timeout=5)
    assert registry.get(task_id)["status"] == "success"
    report = json.loads(
        (task_dir / "report.json").read_text(encoding="utf-8")
    )
    assert report["artifacts"]["video"] == (
        "playwright/video/page.webm"
    )


@pytest.mark.asyncio
async def test_driver_close_failure_still_writes_terminal_state(
    tmp_path,
) -> None:
    """驱动关闭抛异常时仍写入终态与报告，不能卡死任务。"""
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    allow_close.set()
    driver = FakePlaywrightDriver(
        close_started=close_started,
        allow_close=allow_close,
        close_error=RuntimeError("关闭失败"),
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return driver

    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="关闭失败",
        human_takeover=False,
        llm=FinishLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(registry.wait(task_id), timeout=5)
    assert driver.close_calls == 1
    assert registry.get(task_id)["status"] == "success"
    task_dir = store.task_dir(task_id)
    assert (task_dir / "report.html").exists()
    assert (task_dir / "report.json").exists()


@pytest.mark.asyncio
async def test_driver_close_timeout_does_not_hang_task(
    tmp_path,
    monkeypatch,
) -> None:
    """驱动关闭超时后仍写入终态，任务不会无限等待。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS",
        0.02,
    )
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    driver = FakePlaywrightDriver(
        close_started=close_started,
        allow_close=allow_close,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return driver

    registry = TaskRegistry(store=store)
    started = time.monotonic()
    task_id = await registry.start(
        goal="关闭超时",
        human_takeover=False,
        llm=FinishLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(registry.wait(task_id), timeout=5)
    assert time.monotonic() - started < 3
    assert registry.get(task_id)["status"] == "success"
    assert (store.task_dir(task_id) / "report.html").exists()


@pytest.mark.asyncio
async def test_driver_close_runs_on_task_exception(tmp_path) -> None:
    """任务执行异常时仍执行驱动关闭并写入 failed 终态与报告。"""
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    allow_close.set()
    driver = FakePlaywrightDriver(
        close_started=close_started,
        allow_close=allow_close,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return driver

    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="异常路径",
        human_takeover=False,
        llm=RaisingLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(registry.wait(task_id), timeout=5)
    assert driver.close_calls == 1
    assert registry.get(task_id)["status"] == "failed"
    task_dir = store.task_dir(task_id)
    assert (task_dir / "report.html").exists()
    assert (task_dir / "report.json").exists()


@pytest.mark.asyncio
async def test_driver_close_completes_before_stopped_terminal_status(
    tmp_path,
) -> None:
    """取消/停止路径下必须先完成驱动关闭，再暴露 stopped 终态。"""
    store = TraceStore(tmp_path / "traces")
    close_started = asyncio.Event()
    allow_close = asyncio.Event()
    snapshot_started = asyncio.Event()
    driver = FakePlaywrightDriver(
        close_started=close_started,
        allow_close=allow_close,
        snapshot_started=snapshot_started,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return driver

    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="取消路径",
        human_takeover=False,
        llm=HangingLlm(),  # type: ignore[arg-type]
        driver_factory=factory,
        headless=True,
    )
    await asyncio.wait_for(snapshot_started.wait(), timeout=5)
    stop_task = asyncio.create_task(registry.stop(task_id))
    await asyncio.wait_for(close_started.wait(), timeout=5)
    assert not stop_task.done()
    assert registry.get(task_id)["status"] not in {
        "success",
        "failed",
        "stopped",
    }
    allow_close.set()
    assert await asyncio.wait_for(stop_task, timeout=5) is True
    assert driver.close_calls == 1
    assert registry.get(task_id)["status"] == "stopped"
    task_dir = store.task_dir(task_id)
    assert (task_dir / "report.html").exists()
    assert (task_dir / "report.json").exists()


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
    task_dir = registry.store.task_dir(task_id)
    for name in ("status.json", "trace.json", "report.html", "report.md", "report.json"):
        assert (task_dir / name).exists(), name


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
    """自定义 JS 返回空数组时任务失败，保存现场并映射 custom_js_error。"""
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
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS",
        0.2,
    )
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN",
        False,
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
    failure_scene = status.get("failure_scene") or {}
    assert (
        failure_scene.get("screenshot")
        == "screenshots/failure_snapshot.png"
    )
    assert failure_scene.get("dom_html") == "dom/failure_snapshot.html"
    task_dir = store.task_dir(task_id)
    assert (task_dir / "screenshots" / "failure_snapshot.png").exists()
    assert (task_dir / "dom" / "failure_snapshot.html").exists()
    report_md = (task_dir / "report.md").read_text(encoding="utf-8")
    report_html = (task_dir / "report.html").read_text(encoding="utf-8")
    assert "失败现场" in report_md
    assert "screenshots/failure_snapshot.png" in report_md
    assert "screenshots/failure_snapshot.png" in report_html


@pytest.mark.asyncio
async def test_human_handoff_times_out(tmp_path) -> None:
    """人工等待必须有上限；超时不提前写终态，交由 TaskRegistry 收尾。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    handoff = HumanHandoff(store=store)
    with pytest.raises(TimeoutError):
        await handoff.wait_for_human(
            task_id=task_id,
            message="需要验证码",
            timeout_seconds=0.1,
        )
    status = store.read_status(task_id)["status"]
    assert status == "waiting_for_human"
    assert status not in {"success", "failed", "stopped"}


class ProgressInspectingLlm:
    """在第二次模型调用前检查增量落盘进度。"""

    def __init__(self, traces_dir: Path) -> None:
        self.traces_dir = traces_dir
        self.calls = 0
        self.observed: dict = {}

    async def complete_json(self, **kwargs) -> dict:
        self.calls += 1
        if self.calls == 1:
            return {
                "action": "navigate",
                "url": "data:text/html;charset=utf-8,<button>Next</button>",
            }
        task_dirs = sorted(
            [
                child
                for child in self.traces_dir.iterdir()
                if child.is_dir() and (child / "status.json").exists()
            ],
            key=lambda child: child.stat().st_mtime,
        )
        task_dir = task_dirs[-1]
        status = json.loads(
            (task_dir / "status.json").read_text(encoding="utf-8")
        )
        trace = json.loads(
            (task_dir / "trace.json").read_text(encoding="utf-8")
        )
        self.observed = {
            "status": status,
            "trace": trace,
            "step_file": (task_dir / "steps" / "0001.json").exists(),
            "dom_file": (task_dir / "dom" / "0001.json").exists(),
            "screenshot_file": (
                task_dir / "screenshots" / "0001.png"
            ).exists(),
        }
        return {"action": "finish", "status": "success", "summary": "完成"}


@pytest.mark.asyncio
async def test_steps_are_persisted_incrementally_with_progress(
    tmp_path,
) -> None:
    """每完成一步应立即写入 trace/steps/dom/截图并更新 status 进度。"""
    traces_dir = tmp_path / "traces"
    store = TraceStore(traces_dir)
    llm = ProgressInspectingLlm(traces_dir)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="增量落盘",
        human_takeover=False,
        llm=llm,  # type: ignore[arg-type]
        headless=True,
    )
    await registry.wait(task_id)
    observed = llm.observed
    assert observed, "第二次模型调用前应已完成第一步增量落盘"
    status = observed["status"]
    assert status["status"] == "running"
    assert status["steps"] >= 1
    assert status["last_action"] == "navigate"
    assert status["updated_at"] > 0
    assert observed["trace"]
    assert observed["trace"][0]["action"]["action"] == "navigate"
    assert observed["step_file"]
    assert observed["dom_file"]
    assert observed["screenshot_file"]
    final_status = registry.get(task_id)
    assert final_status["status"] == "success"
    assert (store.task_dir(task_id) / "report.html").exists()


class BlockingLlm:
    """第一步正常完成，第二步挂起等待中止。"""

    def __init__(self) -> None:
        self.calls = 0
        self.started = asyncio.Event()

    async def complete_json(self, **kwargs) -> dict:
        self.calls += 1
        if self.calls == 1:
            return {
                "action": "navigate",
                "url": "data:text/html;charset=utf-8,<div>step1</div>",
            }
        self.started.set()
        await asyncio.sleep(30)
        return {"action": "finish", "status": "success", "summary": "x"}


@pytest.mark.asyncio
async def test_stop_saves_steps_status_and_reports(tmp_path) -> None:
    """取消/中止任务时应保存状态、已执行步骤并生成报告。"""
    store = TraceStore(tmp_path / "traces")
    llm = BlockingLlm()
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="中止任务",
        human_takeover=False,
        llm=llm,  # type: ignore[arg-type]
        headless=True,
    )
    await asyncio.wait_for(llm.started.wait(), timeout=10)
    stopped = await registry.stop(task_id)
    assert stopped is True
    status = registry.get(task_id)
    assert status["status"] == "stopped"
    task_dir = store.task_dir(task_id)
    trace = json.loads(
        (task_dir / "trace.json").read_text(encoding="utf-8")
    )
    assert trace
    assert trace[0]["action"]["action"] == "navigate"
    assert (task_dir / "steps" / "0001.json").exists()
    assert (task_dir / "dom" / "0001.json").exists()
    assert (task_dir / "screenshots" / "0001.png").exists()
    for name in ("report.html", "report.md", "report.json"):
        assert (task_dir / name).exists(), name
    report_md = (task_dir / "report.md").read_text(encoding="utf-8")
    assert "navigate" in report_md


class InvalidActionLlm:
    """始终返回非法动作，用于验证解析熔断与统计落盘。"""

    async def complete_json(self, **kwargs) -> dict:
        return {"action": "click"}


@pytest.mark.asyncio
async def test_parse_circuit_open_saves_stats_and_reports(tmp_path) -> None:
    """连续解析失败应熔断，并在 status 中保存统计与最后原始输出。"""
    store = TraceStore(tmp_path / "traces")
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="解析熔断",
        human_takeover=False,
        llm=InvalidActionLlm(),  # type: ignore[arg-type]
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status["error"] == "action_parse_circuit_open"
    assert "熔断" in status["summary"]
    stats = status.get("parse_failure_stats") or {}
    assert stats.get("total", 0) >= 3
    assert stats.get("categories", {}).get("click:ref:missing", 0) >= 3
    assert "click" in str(status.get("last_raw_output") or "")
    task_dir = store.task_dir(task_id)
    for name in ("report.html", "report.md", "report.json"):
        assert (task_dir / name).exists(), name


@pytest.mark.asyncio
async def test_registry_outer_hard_timeout_writes_report(
    tmp_path,
    monkeypatch,
) -> None:
    """外层 wait_for 超时分支也必须写入最终状态与报告。"""
    monkeypatch.setattr(settings, "TASK_TIMEOUT_SECONDS", 0.5)
    monkeypatch.setattr(
        "artemis_web.runtime.task_registry.DEFAULT_TASK_TIMEOUT_GRACE_SECONDS",
        0.2,
    )

    async def hang_run(self, goal):
        await asyncio.sleep(10)

    monkeypatch.setattr(
        "artemis_web.runtime.task_registry.FlashRunner.run",
        hang_run,
    )

    def factory(*, task_id: str, human_takeover: bool) -> PlaywrightDriver:
        return PlaywrightDriver(headless=True, timeout_ms=3000)

    store = TraceStore(tmp_path / "traces")
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="外层超时",
        human_takeover=False,
        llm=SlowLlm(),
        driver_factory=factory,
        headless=True,
    )
    await registry.wait(task_id)
    status = registry.get(task_id)
    assert status["status"] == "failed"
    assert status.get("error") == "timeout"
    task_dir = store.task_dir(task_id)
    for name in ("status.json", "trace.json", "report.html", "report.md", "report.json"):
        assert (task_dir / name).exists(), name
