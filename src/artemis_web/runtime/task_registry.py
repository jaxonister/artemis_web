"""后台任务注册表。

在 MCP 服务进程内以 asyncio 任务执行，状态持久化到 trace 目录。
"""

import asyncio
import base64
import time
from pathlib import Path
from typing import Callable

from artemis_web.agents.flash.runner import FlashRunner, JsonLLM, RunResult
from artemis_web.config.constants import (
    DEFAULT_DRIVER_CLOSE_TOTAL_TIMEOUT_MULTIPLIER,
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


def _ignore_task_result(task: asyncio.Task) -> None:
    """回收被放弃任务的异常，避免未检索异常告警。"""
    if task.cancelled():
        return
    try:
        task.exception()
    except asyncio.CancelledError:
        pass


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
        storage_state: Path | str | None = None,
        save_storage_state: Path | str | None = None,
    ) -> str:
        """启动一个后台任务。

        :return: 任务 ID。
        """
        task_id = self._store.create_task()
        llm_metadata = self._resolve_llm_metadata(llm)
        logger.info(
            "任务 LLM 渠道：task_id={} llm_channel={} llm_model={} "
            "llm_session_id={}",
            task_id,
            llm_metadata["llm_channel"],
            llm_metadata["llm_model"],
            llm_metadata["llm_session_id"],
        )
        self._store.write_status(
            task_id=task_id,
            status=TaskStatus.PENDING,
            goal=goal,
            **llm_metadata,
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
                storage_state=storage_state,
                save_storage_state=save_storage_state,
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
        storage_state: Path | str | None = None,
        save_storage_state: Path | str | None = None,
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
                storage_state=storage_state,
                save_storage_state=save_storage_state,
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
        storage_state: Path | str | None = None,
        save_storage_state: Path | str | None = None,
    ) -> None:
        recorder = TraceRecorder(self._store, task_id)
        driver: PlaywrightDriver | None = None
        runner: FlashRunner | None = None
        result: RunResult | None = None
        recorded_indices: set[int] = set()
        started_at_wall = time.time()
        llm_model = str(
            self._resolve_llm_metadata(llm)["llm_model"] or ""
        )

        def step_callback(step) -> None:
            self._persist_step(
                recorder=recorder,
                task_id=task_id,
                step=step,
                recorded_indices=recorded_indices,
                update_progress=True,
            )

        try:
            driver = self._build_driver(
                task_id=task_id,
                human_takeover=human_takeover,
                driver_factory=driver_factory,
                headless=headless,
                storage_state=storage_state,
                save_storage_state=save_storage_state,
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
                step_timeout_seconds=(
                    settings.ARTEMIS_WEB_STEP_TIMEOUT_SECONDS
                ),
                finish_check_timeout_seconds=(
                    settings.ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS
                ),
                step_callback=step_callback,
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
                result = runner._result(
                    status=TaskStatus.FAILED,
                    summary="任务执行超时",
                    steps=len(runner.transcript.steps),
                    error="timeout",
                )
            result.model = llm_model
            result.browser_engine = settings.BROWSER_ENGINE
            result.headless = driver.is_headless
            self._results[task_id] = result
        except CustomJsConfigError as error:
            finished_at = time.time()
            result = RunResult(
                task_id=task_id,
                status=TaskStatus.FAILED,
                summary=str(error),
                steps=0,
                error=ErrorType.CUSTOM_JS_ERROR.value,
                trace_dir=self._store.task_dir(task_id),
                started_at=started_at_wall,
                finished_at=finished_at,
                duration_ms=int(
                    (finished_at - started_at_wall) * 1000
                ),
                model=llm_model,
                browser_engine=settings.BROWSER_ENGINE,
                headless=(
                    driver.is_headless
                    if driver is not None
                    else settings.BROWSER_HEADLESS
                ),
            )
            self._results[task_id] = result
        except asyncio.CancelledError:
            finished_at = time.time()
            runner_started = (
                runner.started_at
                if runner is not None and runner.started_at
                else started_at_wall
            )
            result = RunResult(
                task_id=task_id,
                status=TaskStatus.STOPPED,
                summary="任务被中止",
                steps=len(runner.transcript.steps) if runner else 0,
                error=None,
                trace_dir=self._store.task_dir(task_id),
                started_at=runner_started,
                finished_at=finished_at,
                duration_ms=int(
                    (finished_at - runner_started) * 1000
                ),
                model=llm_model,
                browser_engine=settings.BROWSER_ENGINE,
                headless=(
                    driver.is_headless
                    if driver is not None
                    else settings.BROWSER_HEADLESS
                ),
            )
            self._results[task_id] = result
            raise
        except Exception as error:  # noqa: BLE001
            logger.exception("任务执行异常：task_id={}", task_id)
            finished_at = time.time()
            runner_started = (
                runner.started_at
                if runner is not None and runner.started_at
                else started_at_wall
            )
            result = RunResult(
                task_id=task_id,
                status=TaskStatus.FAILED,
                summary=str(error),
                steps=len(runner.transcript.steps) if runner else 0,
                error=str(error),
                trace_dir=self._store.task_dir(task_id),
                started_at=runner_started,
                finished_at=finished_at,
                duration_ms=int(
                    (finished_at - runner_started) * 1000
                ),
                model=llm_model,
                browser_engine=settings.BROWSER_ENGINE,
                headless=(
                    driver.is_headless
                    if driver is not None
                    else settings.BROWSER_HEADLESS
                ),
            )
            self._results[task_id] = result
        finally:
            # 收尾顺序：补齐步骤记录 -> 关闭驱动（含 context.close 与录屏封装/
            # 清单）-> 写入终态 -> 生成报告。终态只能在驱动收尾完成后暴露，
            # 避免 CLI 读到终态后立刻强杀进程导致 WebM 截断。
            if runner is not None:
                try:
                    self._record_transcript(
                        recorder=recorder,
                        runner=runner,
                        recorded_indices=recorded_indices,
                    )
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "记录步骤失败：task_id={}",
                        task_id,
                        exc_info=True,
                    )
            close_cancelled = await self._close_driver(
                driver=driver,
                task_id=task_id,
            )
            if result is not None:
                try:
                    recorder.finalize(result=result)
                except Exception:  # noqa: BLE001
                    logger.warning(
                        "写入最终状态失败：task_id={}",
                        task_id,
                        exc_info=True,
                    )
            else:
                logger.warning(
                    "任务未生成结果，跳过写入最终状态：task_id={}",
                    task_id,
                )
            try:
                write_reports(self._store.task_dir(task_id))
            except Exception:  # noqa: BLE001
                logger.warning(
                    "生成报告失败：task_id={}",
                    task_id,
                    exc_info=True,
                )
            self._runners.pop(task_id, None)
            self._tasks.pop(task_id, None)
            if close_cancelled:
                raise asyncio.CancelledError

    async def _close_driver(
        self,
        *,
        driver: PlaywrightDriver | None,
        task_id: str,
    ) -> bool:
        """在终态写入前关闭驱动，并兜底超时、异常与取消。

        关闭流程在独立任务中执行，外层取消不会中断浏览器关闭和录屏收尾；
        超过总兜底超时后放弃等待并记录 warning。

        :return: 关闭期间是否收到取消信号。
        """
        if driver is None:
            return False
        timeout_seconds = max(
            0.0,
            settings.ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS
            * DEFAULT_DRIVER_CLOSE_TOTAL_TIMEOUT_MULTIPLIER,
        )
        close_task = asyncio.create_task(driver.close())
        deadline = asyncio.get_running_loop().time() + timeout_seconds
        was_cancelled = False
        while not close_task.done():
            remaining = deadline - asyncio.get_running_loop().time()
            if remaining <= 0:
                close_task.cancel()
                close_task.add_done_callback(_ignore_task_result)
                logger.warning(
                    "关闭浏览器超时，已放弃等待并继续写入终态："
                    "task_id={} timeout={}s",
                    task_id,
                    timeout_seconds,
                )
                return was_cancelled
            try:
                await asyncio.wait({close_task}, timeout=remaining)
            except asyncio.CancelledError:
                was_cancelled = True
                logger.warning(
                    "关闭浏览器期间收到取消信号，等待关闭收尾完成："
                    "task_id={}",
                    task_id,
                )
                continue
        try:
            close_task.result()
        except asyncio.CancelledError:
            logger.warning("关闭浏览器被取消：task_id={}", task_id)
        except Exception:  # noqa: BLE001
            logger.warning(
                "关闭浏览器失败，继续写入终态：task_id={}",
                task_id,
                exc_info=True,
            )
        return was_cancelled

    @staticmethod
    def _resolve_llm_metadata(llm: JsonLLM) -> dict[str, str | None]:
        """提取可用于日志与状态文件的 LLM 渠道元数据（不含密钥）。"""
        raw_channel = getattr(llm, "channel", None)
        channel = str(raw_channel or settings.LLM_CHANNEL)
        raw_model = getattr(llm, "model", None)
        model = str(raw_model) if raw_model else settings.OPENAI_MODEL
        raw_session_id = getattr(llm, "session_id", None)
        return {
            "llm_channel": channel,
            "llm_model": model,
            "llm_session_id": (
                str(raw_session_id) if raw_session_id is not None else None
            ),
        }

    def _build_driver(
        self,
        *,
        task_id: str,
        human_takeover: bool,
        driver_factory: DriverFactory | None,
        headless: bool | None,
        storage_state: Path | str | None = None,
        save_storage_state: Path | str | None = None,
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
        task_dir = self._store.task_dir(task_id)
        resolved_storage_state = (
            storage_state
            if storage_state is not None
            else settings.ARTEMIS_WEB_STORAGE_STATE
        )
        resolved_save_storage_state = (
            save_storage_state
            if save_storage_state is not None
            else settings.ARTEMIS_WEB_SAVE_STORAGE_STATE
        )
        return PlaywrightDriver(
            engine=settings.BROWSER_ENGINE,
            headless=options["headless"],
            timeout_ms=settings.BROWSER_TIMEOUT_MS,
            action_timeout_ms=settings.ARTEMIS_WEB_ACTION_TIMEOUT_MS,
            viewport_width=settings.BROWSER_VIEWPORT_WIDTH,
            viewport_height=settings.BROWSER_VIEWPORT_HEIGHT,
            trace_dir=playwright_dir,
            video_dir=video_dir,
            storage_state=resolved_storage_state,
            save_storage_state=resolved_save_storage_state,
            download_dir=task_dir / "downloads",
        )

    def _record_transcript(
        self,
        *,
        recorder: TraceRecorder,
        runner: FlashRunner,
        recorded_indices: set[int] | None = None,
    ) -> None:
        """补齐尚未落盘的步骤记录。"""
        recorded = (
            recorded_indices if recorded_indices is not None else set()
        )
        for step in runner.transcript.steps:
            if step.index in recorded:
                continue
            self._persist_step(
                recorder=recorder,
                task_id=runner.task_id,
                step=step,
                recorded_indices=recorded,
                update_progress=False,
            )

    def _persist_step(
        self,
        *,
        recorder: TraceRecorder,
        task_id: str,
        step,
        recorded_indices: set[int],
        update_progress: bool,
    ) -> None:
        """把单个步骤写入 trace/steps/dom/截图，并更新运行进度。"""
        if step.index in recorded_indices:
            return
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
        recorded_indices.add(step.index)
        if not update_progress:
            return
        try:
            action_name = (
                str(step.action.get("action") or "")
                if isinstance(step.action, dict)
                else ""
            )
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.RUNNING,
                steps=step.index,
                last_action=action_name,
                last_status=step.status,
                last_message=step.message[:500],
                last_error=(
                    step.message[:500]
                    if step.status == "error"
                    else None
                ),
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "更新运行进度失败：task_id={}, error={}",
                task_id,
                error,
            )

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
