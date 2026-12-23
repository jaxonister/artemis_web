"""后台任务注册表。

在 MCP 服务进程内以 asyncio 任务执行，状态持久化到 trace 目录。
"""

import asyncio
import base64
import time
from typing import Callable

from artemis_web.agents.flash.runner import FlashRunner, JsonLLM, RunResult
from artemis_web.config.constants import (
    DEFAULT_TASK_MAX_STEPS,
    DEFAULT_TASK_TIMEOUT_GRACE_SECONDS,
)
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.perception.custom_js import CustomJsConfigError
from artemis_web.reporting import write_reports
from artemis_web.runtime.human_handoff import HumanHandoff
from artemis_web.runtime.sessions import resolve_browser_options
from artemis_web.trace.recorder import TraceRecorder
from artemis_web.trace.store import TraceStore
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

DriverFactory = Callable[..., PlaywrightDriver]


class TaskRegistry:
    """管理后台任务的生命周期。"""

    def __init__(self, *, store: TraceStore) -> None:
        self._store = store
        self._human_handoff = HumanHandoff(store=store)
        self._tasks: dict[str, asyncio.Task] = {}
        self._runners: dict[str, FlashRunner] = {}
        self._results: dict[str, RunResult] = {}

    @property
    def store(self) -> TraceStore:
        """返回任务使用的 trace 存储。"""
        return self._store

    async def start(
        self,
        *,
        goal: str,
        human_takeover: bool,
        llm: JsonLLM,
        driver_factory: DriverFactory | None = None,
        headless: bool | None = None,
        max_steps: int | None = None,
    ) -> str:
        """启动一个后台任务。

        :return: 任务 ID。
        """
        task_id = self._store.create_task()
        self._store.write_status(
            task_id=task_id,
            status=TaskStatus.PENDING,
            goal=goal,
        )
        task = asyncio.create_task(
            self._run_task(
                task_id=task_id,
                goal=goal,
                human_takeover=human_takeover,
                llm=llm,
                driver_factory=driver_factory,
                headless=headless,
                max_steps=max_steps,
            )
        )
        self._tasks[task_id] = task
        return task_id

    def run_sync(
        self,
        *,
        goal: str,
        human_takeover: bool,
        llm: JsonLLM,
        driver_factory: DriverFactory | None = None,
        headless: bool | None = None,
        max_steps: int | None = None,
    ) -> str:
        """同步启动任务并等待结束。

        内部通过 ``asyncio.run`` 驱动异步引擎，调用方无需接触 async/await。

        :return: 任务 ID。
        """

        async def _execute() -> str:
            task_id = await self.start(
                goal=goal,
                human_takeover=human_takeover,
                llm=llm,
                driver_factory=driver_factory,
                headless=headless,
                max_steps=max_steps,
            )
            await self.wait(task_id)
            return task_id

        return asyncio.run(_execute())

    async def _run_task(
        self,
        *,
        task_id: str,
        goal: str,
        human_takeover: bool,
        llm: JsonLLM,
        driver_factory: DriverFactory | None,
        headless: bool | None,
        max_steps: int | None,
    ) -> None:
        recorder = TraceRecorder(self._store, task_id)
        driver: PlaywrightDriver | None = None
        runner: FlashRunner | None = None
        try:
            driver = self._build_driver(
                task_id=task_id,
                human_takeover=human_takeover,
                driver_factory=driver_factory,
                headless=headless,
            )
            await driver.launch()
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.RUNNING,
                goal=goal,
            )
            runner = FlashRunner(
                driver=driver,
                llm=llm,
                max_steps=max_steps or DEFAULT_TASK_MAX_STEPS,
                task_timeout_seconds=settings.TASK_TIMEOUT_SECONDS,
                task_id=task_id,
                trace_dir=self._store.task_dir(task_id),
                human_handler=self._human_handoff,
                stagnation_steps=settings.ARTEMIS_WEB_STAGNATION_STEPS,
                vision_mode=settings.ARTEMIS_WEB_VISION_MODE,
            )
            self._runners[task_id] = runner
            try:
                result = await asyncio.wait_for(
                    runner.run(goal=goal),
                    timeout=(
                        settings.TASK_TIMEOUT_SECONDS
                        + DEFAULT_TASK_TIMEOUT_GRACE_SECONDS
                    ),
                )
            except asyncio.TimeoutError:
                finished_at = time.time()
                result = RunResult(
                    task_id=task_id,
                    status=TaskStatus.FAILED,
                    summary="任务执行超时",
                    steps=len(runner.transcript.steps),
                    error="timeout",
                    trace_dir=self._store.task_dir(task_id),
                    started_at=runner.started_at,
                    finished_at=finished_at,
                    duration_ms=(
                        int((finished_at - runner.started_at) * 1000)
                        if runner.started_at
                        else 0
                    ),
                    model=settings.OPENAI_MODEL,
                    browser_engine=settings.BROWSER_ENGINE,
                    headless=driver.is_headless,
                )
                recorder.finalize(result=result)
                self._results[task_id] = result
                return
            result.model = settings.OPENAI_MODEL
            result.browser_engine = settings.BROWSER_ENGINE
            result.headless = driver.is_headless
            self._results[task_id] = result
            recorder.finalize(result=result)
        except CustomJsConfigError as error:
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.FAILED,
                summary=str(error),
                error=ErrorType.CUSTOM_JS_ERROR.value,
            )
        except asyncio.CancelledError:
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.STOPPED,
                summary="任务被中止",
            )
            raise
        except Exception as error:  # noqa: BLE001
            logger.exception("任务执行异常：task_id={}", task_id)
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.FAILED,
                summary=str(error),
                error=str(error),
            )
        finally:
            if runner is not None:
                self._record_transcript(recorder=recorder, runner=runner)
            try:
                write_reports(self._store.task_dir(task_id))
            except Exception:  # noqa: BLE001
                logger.warning("生成报告失败：task_id={}", task_id)
            self._runners.pop(task_id, None)
            self._tasks.pop(task_id, None)
            if driver is not None:
                try:
                    await driver.close()
                except Exception:  # noqa: BLE001
                    logger.warning("关闭浏览器失败：task_id={}", task_id)

    def _build_driver(
        self,
        *,
        task_id: str,
        human_takeover: bool,
        driver_factory: DriverFactory | None,
        headless: bool | None,
    ) -> PlaywrightDriver:
        if driver_factory is not None:
            return driver_factory(
                task_id=task_id,
                human_takeover=human_takeover,
            )
        resolved_headless = (
            settings.BROWSER_HEADLESS if headless is None else headless
        )
        options = resolve_browser_options(
            headless=resolved_headless,
            human_takeover=human_takeover,
        )
        playwright_dir = self._store.task_dir(task_id) / "playwright"
        video_dir = (
            playwright_dir / "video"
            if settings.ARTEMIS_WEB_VIDEO_ENABLED
            else None
        )
        return PlaywrightDriver(
            engine=settings.BROWSER_ENGINE,
            headless=options["headless"],
            timeout_ms=settings.BROWSER_TIMEOUT_MS,
            trace_dir=playwright_dir,
            video_dir=video_dir,
        )

    def _record_transcript(
        self,
        *,
        recorder: TraceRecorder,
        runner: FlashRunner,
    ) -> None:
        for step in runner.transcript.steps:
            recorder.record_step(
                index=step.index,
                action=step.action,
                result={"status": step.status, "message": step.message},
                before_url=step.before_url,
                after_url=step.after_url,
                target=step.target,
                strategy=step.strategy,
                perception=step.perception,
                elements=step.elements,
                assertion=step.assertion,
                targets=step.targets,
                alerts=step.alerts,
                started_at=step.started_at,
                duration_ms=step.duration_ms,
                timings=step.timings,
            )
            if step.screenshot_base64:
                try:
                    recorder.save_screenshot(
                        index=step.index,
                        content=base64.b64decode(step.screenshot_base64),
                    )
                except Exception:  # noqa: BLE001
                    logger.warning("保存截图失败：step={}", step.index)

    async def wait(self, task_id: str) -> None:
        """等待任务结束。"""
        task = self._tasks.get(task_id)
        if task is None:
            return
        try:
            await task
        except asyncio.CancelledError:
            pass
        finally:
            self._tasks.pop(task_id, None)

    def get(self, task_id: str) -> dict:
        """读取任务状态。"""
        return self._store.read_status(task_id)

    def get_runner(self, task_id: str) -> FlashRunner | None:
        """返回运行中的 FlashRunner（用于实时页面观察）。"""
        return self._runners.get(task_id)

    def get_result(self, task_id: str) -> RunResult | None:
        """返回任务最终结果。"""
        return self._results.get(task_id)

    async def stop(self, task_id: str) -> bool:
        """中止任务。

        :return: 是否找到并中止了任务。
        """
        task = self._tasks.get(task_id)
        if task is None or task.done():
            return False
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        return True

    def resume(self, task_id: str) -> bool:
        """恢复等待人工的任务。"""
        return self._human_handoff.resume(task_id)

    def list_tasks(self) -> list[dict]:
        """列出所有任务。"""
        return self._store.list_tasks()
