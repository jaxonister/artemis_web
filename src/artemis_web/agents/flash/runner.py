"""Flash 单循环执行器。

单模型完成「观察 → 决策 → 执行 → 自检」，不引入 Planner/Checker 多 Agent。
"""

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel

from artemis_web.agents.flash.context import build_step_prompt
from artemis_web.agents.flash.finish_checker import (
    FinishChecker,
    FinishVerdict,
)
from artemis_web.config.constants import (
    DEFAULT_ACTION_RETRY_TIMES,
    DEFAULT_FINISH_CHECK_MAX_REJECTIONS,
    DEFAULT_HUMAN_HANDOFF_TIMEOUT_SECONDS,
    DEFAULT_REPEATED_ACTION_LIMIT,
    DEFAULT_STAGNATION_STEPS,
    DEFAULT_TASK_MAX_STEPS,
    DEFAULT_TASK_TIMEOUT_SECONDS,
)
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor, PageSnapshot
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.prompts import SYSTEM_PROMPT, format_alerts
from artemis_web.llm.schemas import (
    Action,
    AssertAction,
    BatchAction,
    CheckAction,
    ClearAction,
    ClickAction,
    ClickSequenceAction,
    ClickXYAction,
    DismissOverlaysAction,
    DoubleClickAction,
    DragAction,
    EraseAction,
    EvalJsAction,
    FillAction,
    FinishAction,
    FocusAction,
    FocusAndClearAction,
    HistoryAction,
    HoverAction,
    LongPressAction,
    NavigateAction,
    OcrAction,
    PressKeyAction,
    ReadAction,
    ReloadAction,
    RequestHumanAction,
    RightClickAction,
    ScreenshotAction,
    ScrollAction,
    SelectAction,
    SolveCaptchaAction,
    SwipeAction,
    TabsAction,
    TypeAction,
    UploadAction,
    WaitAction,
    parse_action,
)
from artemis_web.memory.task_memory import TaskMemory
from artemis_web.memory.transcript import StepRecord, Transcript
from artemis_web.perception.blocking import (
    BlockPageInfo,
    detect_block_page,
    snapshot_text,
)
from artemis_web.perception.ocr import (
    ModelOcr,
    OcrError,
    OcrHandler,
    build_ocr_handler,
    sanitize_captcha,
)
from artemis_web.perception.extractor import is_interactive_element
from artemis_web.perception.custom_js import CustomJsError
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)


class JsonLLM(Protocol):
    """执行器依赖的最小 LLM 协议。"""

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """返回 JSON 对象。"""

    @property
    def usage(self) -> dict[str, int]:
        """返回累计 token 用量。"""


class HumanHandler(Protocol):
    """人工接管处理器协议。"""

    async def wait_for_human(self, *, task_id: str, message: str) -> None:
        """等待人工处理完成。"""


class RunResult(BaseModel):
    """一次 Flash 执行的最终结果。"""

    task_id: str
    status: TaskStatus
    summary: str = ""
    steps: int = 0
    error: str | None = None
    trace_dir: Path | None = None
    started_at: float = 0.0
    finished_at: float = 0.0
    duration_ms: int = 0
    model: str = ""
    browser_engine: str = ""
    headless: bool = False
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class HumanHandoffRequired(Exception):
    """需要人工接管时抛出的信号。"""

    def __init__(self, *, message: str, steps: int) -> None:
        super().__init__(message)
        self.message = message
        self.steps = steps


class FlashRunner:
    """单模型闭环执行器。"""

    def __init__(
        self,
        *,
        driver: PlaywrightDriver,
        llm: JsonLLM,
        max_steps: int = DEFAULT_TASK_MAX_STEPS,
        task_timeout_seconds: int = DEFAULT_TASK_TIMEOUT_SECONDS,
        task_id: str | None = None,
        trace_dir: Path | None = None,
        human_handler: HumanHandler | None = None,
        human_timeout_seconds: float = DEFAULT_HUMAN_HANDOFF_TIMEOUT_SECONDS,
        stagnation_steps: int = DEFAULT_STAGNATION_STEPS,
        vision_mode: str = "off",
        ocr_handler: OcrHandler | None = None,
        finish_checker: FinishChecker | None = None,
        task_memory: TaskMemory | None = None,
    ) -> None:
        self.driver = driver
        self.llm = llm
        self.max_steps = max_steps
        self.task_timeout_seconds = task_timeout_seconds
        self.task_id = task_id or uuid.uuid4().hex
        self.trace_dir = trace_dir
        self.human_handler = human_handler
        self.human_timeout_seconds = human_timeout_seconds
        self.stagnation_steps = stagnation_steps
        self.vision_mode = vision_mode
        self.ocr_handler = (
            ocr_handler
            if ocr_handler is not None
            else self._build_default_ocr_handler(llm)
        )
        self.finish_checker = (
            finish_checker
            if finish_checker is not None
            else (
                FinishChecker(llm)
                if settings.ARTEMIS_WEB_FINISH_CHECK
                else None
            )
        )
        self._finish_rejections = 0
        self._dialog_event_count = 0
        self.task_memory = (
            task_memory
            if task_memory is not None
            else (
                TaskMemory()
                if settings.ARTEMIS_WEB_TASK_MEMORY
                else None
            )
        )
        self.transcript = Transcript()
        self._last_assertion: dict | None = None
        self._last_targets: list[dict] = []
        self._screenshot_counter = 0
        self._started_at = 0.0
        self._failure_counts: dict[str, int] = {}
        self._progress_key: tuple | None = None
        self._progress_count = 0
        self._last_action_name: str | None = None
        self._last_error_type: str | None = None

    @property
    def started_at(self) -> float:
        """返回任务开始时间戳（秒）。"""
        return self._started_at

    @staticmethod
    def _build_default_ocr_handler(llm: JsonLLM) -> OcrHandler | None:
        """未显式注入时构造 OCR 处理器。

        配置了任一 OCR_* 时使用独立 OCR 模型；否则复用执行任务的
        同一个模型实例（要求其支持 complete_text 与图片输入）。
        """
        if (
            settings.OCR_MODEL
            or settings.OCR_BASE_URL
            or settings.OCR_API_KEY
        ):
            return build_ocr_handler()
        if callable(getattr(llm, "complete_text", None)):
            return ModelOcr(client=llm)  # type: ignore[arg-type]
        return None

    async def run(self, goal: str) -> RunResult:
        """执行任务直到结束或触发保护。

        ``max_steps <= 0`` 表示不限制步数，任务会一直执行到
        ``finish``、超时、无进展或重复动作保护触发。

        :param goal: 自然语言任务目标（包含目标网址）。
        :return: 执行结果。
        """
        started_at = time.monotonic()
        self._started_at = time.time()

        last_result = ""
        repeated_key: tuple | None = None
        repeated_count = 0

        step_index = 0
        while True:
            step_index += 1
            if self.max_steps > 0 and step_index > self.max_steps:
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=f"达到最大步数 {self.max_steps}",
                    steps=self.max_steps,
                    error="max_steps",
                )
            if time.monotonic() - started_at > self.task_timeout_seconds:
                return self._result(
                    status=TaskStatus.FAILED,
                    summary="任务执行超时",
                    steps=step_index - 1,
                    error="timeout",
                )

            step_started_at = time.time()
            snapshot_started = time.monotonic()
            try:
                snapshot = await self.driver.snapshot()
            except CustomJsError as error:
                detail = (
                    f"{error.code}: {error.detail}"
                    if error.detail
                    else error.code
                )
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=f"过滤器失败：{detail}",
                    steps=step_index - 1,
                    error=ErrorType.CUSTOM_JS_ERROR.value,
                )
            snapshot_ms = int(
                (time.monotonic() - snapshot_started) * 1000
            )
            block_info = await self._detect_block_page(snapshot)
            if block_info is not None:
                self.transcript.add_step(
                    record=StepRecord(
                        index=step_index,
                        action={
                            "action": "block_page",
                            "marker": block_info.marker,
                        },
                        status="error",
                        message=(
                            "检测到反爬/安全验证页面："
                            f"{block_info.label}"
                        ),
                        before_url=snapshot.url,
                        after_url=self.driver.current_url,
                        screenshot_base64=(
                            await self._capture_screenshot()
                        ),
                        perception=self._perception_metadata(snapshot),
                        started_at=step_started_at,
                        duration_ms=int(
                            (time.time() - step_started_at) * 1000
                        ),
                        elements=[
                            element.model_dump()
                            for element in snapshot.elements
                        ],
                    )
                )
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "检测到反爬/安全验证页面："
                        f"{block_info.label}，已停止执行"
                    ),
                    steps=step_index,
                    error=ErrorType.ANTI_BOT_BLOCKED.value,
                )
            if self.task_memory is not None:
                self.task_memory.reconcile(
                    snapshot=snapshot,
                    step_index=step_index,
                )
            images = await self._build_vision_images(
                snapshot=snapshot,
                last_action_name=self._last_action_name,
            )
            snapshot.vision_used = bool(images)
            llm_started = time.monotonic()
            try:
                action = await self._ask_action(
                    goal=goal,
                    snapshot=snapshot,
                    last_result=last_result,
                    images=images,
                )
            except Exception as error:  # noqa: BLE001
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=f"LLM 调用失败：{error}",
                    steps=step_index - 1,
                    error=ErrorType.LLM_ERROR.value,
                )
            llm_ms = int((time.monotonic() - llm_started) * 1000)

            if action is None:
                return self._result(
                    status=TaskStatus.FAILED,
                    summary="模型输出连续无法解析",
                    steps=step_index - 1,
                    error="llm_parse_error",
                )

            self._last_action_name = action.action
            if isinstance(action, FinishAction):
                status = (
                    TaskStatus.SUCCESS
                    if action.status == "success"
                    else TaskStatus.FAILED
                )
                if (
                    status is TaskStatus.SUCCESS
                    and self.finish_checker is not None
                ):
                    verdict = await self._verify_finish(
                        goal=goal,
                        action=action,
                        snapshot=snapshot,
                    )
                    if not verdict.completed:
                        self._finish_rejections += 1
                        reason = verdict.reason or "未提供完成证据"
                        message = f"完成校验未通过：{reason}"
                        if verdict.missing:
                            message += (
                                "；缺少：" + "；".join(verdict.missing)
                            )
                        self.transcript.add_step(
                            record=StepRecord(
                                index=step_index,
                                action={
                                    "action": "finish_check",
                                    "completed": False,
                                    "reason": reason,
                                    "missing": verdict.missing,
                                },
                                status="error",
                                message=message,
                                before_url=snapshot.url,
                                after_url=self.driver.current_url,
                                screenshot_base64=(
                                    await self._capture_screenshot()
                                ),
                                perception=self._perception_metadata(snapshot),
                                started_at=step_started_at,
                                duration_ms=int(
                                    (time.time() - step_started_at) * 1000
                                ),
                                elements=[
                                    element.model_dump()
                                    for element in snapshot.elements
                                ],
                            )
                        )
                        if (
                            self._finish_rejections
                            >= DEFAULT_FINISH_CHECK_MAX_REJECTIONS
                        ):
                            return self._result(
                                status=TaskStatus.FAILED,
                                summary=f"任务完成校验未通过：{reason}",
                                steps=step_index,
                                error="finish_unverified",
                            )
                        last_result = (
                            f"{message}。请继续执行任务，不要直接 finish。"
                        )
                        continue
                self.transcript.add_step(
                    record=StepRecord(
                        index=step_index,
                        action=action.model_dump(),
                        status="ok" if status is TaskStatus.SUCCESS else "error",
                        message=action.summary,
                        memory=action.memory,
                        before_url=snapshot.url,
                        after_url=self.driver.current_url,
                        screenshot_base64=(
                            await self._capture_screenshot()
                        ),
                        perception=self._perception_metadata(snapshot),
                        started_at=step_started_at,
                        duration_ms=int(
                            (time.time() - step_started_at) * 1000
                        ),
                        elements=[
                            element.model_dump()
                            for element in snapshot.elements
                        ],
                    )
                )
                return self._result(
                    status=status,
                    summary=action.summary,
                    steps=step_index,
                    error=None,
                )

            if isinstance(action, RequestHumanAction):
                message = action.message or "需要人工接管"
                if getattr(self.driver, "is_headless", False):
                    self.transcript.add_step(
                        record=StepRecord(
                            index=step_index,
                            action=action.model_dump(),
                            status="error",
                            message="当前为无头模式，无法人工接管",
                            before_url=snapshot.url,
                            after_url=self.driver.current_url,
                            screenshot_base64=(
                            await self._capture_screenshot()
                        ),
                            perception=self._perception_metadata(snapshot),
                        started_at=step_started_at,
                        duration_ms=int(
                            (time.time() - step_started_at) * 1000
                        ),
                            elements=[
                                element.model_dump()
                                for element in snapshot.elements
                            ],
                        )
                    )
                    return self._result(
                        status=TaskStatus.FAILED,
                        summary=(
                            "当前为无头模式，无法人工接管；"
                            "请使用 --takeover 重新启动"
                        ),
                        steps=step_index,
                        error="human_handoff_headless",
                    )
                self.transcript.add_step(
                    record=StepRecord(
                        index=step_index,
                        action=action.model_dump(),
                        status="waiting",
                        message=message,
                        before_url=snapshot.url,
                        after_url=self.driver.current_url,
                        screenshot_base64=(
                            await self._capture_screenshot()
                        ),
                        perception=self._perception_metadata(snapshot),
                        started_at=step_started_at,
                        duration_ms=int(
                            (time.time() - step_started_at) * 1000
                        ),
                        elements=[
                            element.model_dump()
                            for element in snapshot.elements
                        ],
                    )
                )
                if self.human_handler is not None:
                    try:
                        await self.human_handler.wait_for_human(
                            task_id=self.task_id,
                            message=message,
                            timeout_seconds=self.human_timeout_seconds,
                        )
                    except TimeoutError:
                        return self._result(
                            status=TaskStatus.FAILED,
                            summary="人工接管超时",
                            steps=step_index,
                            error="human_handoff_timeout",
                        )
                    last_result = "人工已接管并恢复"
                    continue
                raise HumanHandoffRequired(
                    message=message,
                    steps=step_index,
                )

            # 目标元素用稳定身份参与动作键：ref 会随快照变化，
            # 同一个元素即使换了编号也应视为“同一个动作”。
            # 旧 ref 不在当前快照时这里不报错，交给动作执行阶段返回 stale_ref。
            try:
                target_element = self._element_for(
                    snapshot=snapshot,
                    ref=self._primary_target_ref(action),
                )
            except ActionError:
                target_element = None
            action_key = self._action_key(
                action=action,
                target_element=target_element,
            )
            if action_key == repeated_key and action_key[1] is not None:
                repeated_count += 1
            else:
                repeated_key = action_key
                repeated_count = 1
            if (
                action_key[1] is not None
                and repeated_count >= DEFAULT_REPEATED_ACTION_LIMIT
            ):
                return self._result(
                    status=TaskStatus.FAILED,
                    summary="检测到重复动作，疑似死循环",
                    steps=step_index - 1,
                    error="repeated_action",
                )

            self._last_assertion = None
            self._last_targets = []
            self.driver.clear_last_alerts()
            before_url = snapshot.url
            target: dict = {}
            step_screenshot = ""
            screenshot_started = time.monotonic()
            highlight_active = False
            action_ms = 0
            screenshot_ms = 0
            result_message = ""
            skipped = False
            try:
                if target_element is not None:
                    target = target_element.model_dump()
                    if self.driver.is_highlight_enabled:
                        try:
                            await self.driver.highlight_element(
                                target_element
                            )
                            highlight_active = True
                        except Exception as error:  # noqa: BLE001
                            logger.debug(
                                "元素高亮失败，使用普通截图：{}",
                                error,
                            )
                step_screenshot = await self._capture_screenshot()
                screenshot_ms = int(
                    (time.monotonic() - screenshot_started) * 1000
                )
                action_started = time.monotonic()
                self.driver.reset_feedback_timer()
                try:
                    skip_message = self._duplicate_skip_message(
                        action=action,
                        target_element=target_element,
                        snapshot=snapshot,
                    )
                    if skip_message:
                        result_message = skip_message
                        skipped = True
                    else:
                        result_message = (
                            await self._execute_with_overlay_retry(
                                action=action,
                                snapshot=snapshot,
                            )
                        )
                    step_status = "ok"
                    step_message = result_message or "成功"
                    self._last_error_type = None
                finally:
                    action_ms = int(
                        (time.monotonic() - action_started) * 1000
                    )
                    if highlight_active:
                        await self.driver.clear_highlight()
            except ActionError as error:
                step_status = "error"
                step_message = f"失败[{error.error_type.value}]：{error.message}"
                self._last_error_type = error.error_type.value

            feedback_alerts = self.driver.last_alerts
            feedback_text = format_alerts(feedback_alerts)
            if feedback_text:
                step_message = f"{step_message}；{feedback_text}"
            dialog_events = getattr(self.driver, "dialog_events", [])
            if len(dialog_events) > self._dialog_event_count:
                new_events = dialog_events[self._dialog_event_count :]
                self._dialog_event_count = len(dialog_events)
                dialog_text = "；".join(
                    f"对话框({event.get('type', '')}): "
                    f"{str(event.get('message', ''))[:300]}"
                    for event in new_events
                )
                if dialog_text:
                    step_message = f"{step_message}；{dialog_text}"
            step_alerts = feedback_alerts or snapshot.alerts

            if step_status == "error":
                target_name = str(target.get("name", ""))
                failure_key = (
                    f"{getattr(action, 'action', '')}:{target_name}"
                )
                self._failure_counts[failure_key] = (
                    self._failure_counts.get(failure_key, 0) + 1
                )
                if self._failure_counts[failure_key] >= 2:
                    step_message += (
                        "（同一目标已多次失败，请换策略，"
                        "不要重复同一动作）"
                    )

            if self.task_memory is not None:
                self.task_memory.record_action_result(
                    action=action,
                    snapshot=snapshot,
                    step_index=step_index,
                    status=step_status,
                    result_message=result_message,
                    skipped=skipped,
                )

            timings = {
                "snapshot_ms": snapshot_ms,
                "llm_ms": llm_ms,
                "screenshot_ms": screenshot_ms,
                "action_ms": action_ms,
                "feedback_ms": self.driver.last_feedback_ms,
            }
            self.transcript.add_step(
                record=StepRecord(
                    index=step_index,
                    action=action.model_dump(),
                    status=step_status,
                    message=step_message,
                    memory=action.memory,
                    before_url=before_url,
                    after_url=self.driver.current_url,
                    target=target,
                    screenshot_base64=step_screenshot,
                    strategy=(
                        self.driver.last_resolution_strategy or ""
                        if getattr(action, "ref", None)
                        else ""
                    ),
                    perception=self._perception_metadata(snapshot),
                    elements=[
                        element.model_dump()
                        for element in snapshot.elements
                    ],
                    assertion=self._last_assertion,
                    targets=self._last_targets,
                    alerts=[
                        alert.model_dump() for alert in step_alerts
                    ],
                    started_at=step_started_at,
                    duration_ms=int(
                        (time.time() - step_started_at) * 1000
                    ),
                    timings=timings,
                )
            )
            last_result = step_message

            progress_key = (
                snapshot.url,
                snapshot.title,
                snapshot.scroll_signature,
                tuple(
                    sorted(alert.text for alert in step_alerts)
                ),
                action_key,
            )
            if progress_key == self._progress_key:
                self._progress_count += 1
            else:
                self._progress_key = progress_key
                self._progress_count = 1
            if (
                self.stagnation_steps > 0
                and self._progress_count >= self.stagnation_steps
            ):
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "任务无进展：页面连续 "
                        f"{self.stagnation_steps} 步未变化"
                    ),
                    steps=step_index,
                    error="no_progress",
                )

    async def _capture_screenshot(self) -> str:
        """截取当前页面作为步骤截图，失败时返回空串。"""
        try:
            return await self.driver.capture_screenshot_base64()
        except Exception as error:  # noqa: BLE001
            logger.debug("步骤截图失败，已跳过：{}", error)
            return ""

    async def _build_vision_images(
        self,
        *,
        snapshot: PageSnapshot,
        last_action_name: str | None,
    ) -> list[str]:
        """按视觉模式决定是否附带当前页面截图。"""
        if self.vision_mode == "off":
            return []
        should_attach = self.vision_mode == "always"
        if self.vision_mode == "on_demand":
            if self._last_error_type in {
                "covered",
                "not_found",
                "stale_ref",
            }:
                should_attach = True
            elif last_action_name == "screenshot":
                should_attach = True
            elif any(
                element.tag == "canvas"
                for element in snapshot.elements
            ):
                should_attach = True
            elif (
                any(
                    element.container.startswith("dialog:")
                    for element in snapshot.elements
                )
                and not any(
                    element.name == "关闭"
                    for element in snapshot.elements
                )
            ):
                should_attach = True
            elif (
                sum(
                    1
                    for element in snapshot.elements
                    if is_interactive_element(element)
                )
                < 3
            ):
                should_attach = True
        if not should_attach:
            return []
        try:
            return [await self.driver.capture_vision_image()]
        except Exception as error:  # noqa: BLE001
            logger.warning("视觉截图失败，跳过：{}", error)
            return []

    async def _ask_action(
        self,
        *,
        goal: str,
        snapshot: PageSnapshot,
        last_result: str,
        images: list[str] | None = None,
    ) -> Action | None:
        """请求并解析下一步动作，失败时带修复提示重试。"""
        user_prompt = build_step_prompt(
            goal=goal,
            snapshot=snapshot,
            transcript_text=self.transcript.compact(),
            last_result=last_result,
            vision_attached=bool(images),
            task_memory_text=(
                self.task_memory.format_for_prompt(
                    page_key=snapshot.url
                )
                if self.task_memory is not None
                else ""
            ),
        )
        for _ in range(DEFAULT_ACTION_RETRY_TIMES):
            raw_action: dict | None = None
            try:
                raw_action = await self.llm.complete_json(
                    system=SYSTEM_PROMPT,
                    user=user_prompt,
                    images=images,
                )
                return parse_action(raw_action)
            except ActionParseError as error:
                logger.warning(
                    "动作解析失败：{}；模型输出={}",
                    error,
                    str(raw_action)[:800] if raw_action is not None else "",
                )
                user_prompt = (
                    f"{user_prompt}\n\n上一次输出不合法：{error}\n"
                    "请只输出一个合法动作 JSON。"
                )
        return None

    def _duplicate_skip_message(
        self,
        *,
        action: Action,
        target_element: ElementDescriptor | None,
        snapshot: PageSnapshot,
    ) -> str:
        """返回同字段同值重复写入的跳过说明；不适用时返回空串。"""
        if self.task_memory is None or target_element is None:
            return ""
        return self.task_memory.duplicate_message(
            action=action,
            element=target_element,
            page_key=snapshot.url,
        )

    @staticmethod
    def _action_key(
        *,
        action: Action,
        target_element: ElementDescriptor | None,
    ) -> tuple:
        """生成动作键，用于重复动作与无进展判定。

        :param action: 当前动作。
        :param target_element: 动作指向的元素；没有目标时为 ``None``。
        :return: 可比较的元组，索引 1 为目标身份（无目标为 ``None``）。
        """
        data = action.model_dump()
        steps_key = (
            json.dumps(
                data.get("steps"),
                ensure_ascii=False,
                sort_keys=True,
            )
            if data.get("steps")
            else ""
        )
        return (
            data.get("action"),
            FlashRunner._target_identity(target_element),
            data.get("text"),
            data.get("value"),
            data.get("url"),
            data.get("key"),
            data.get("kind"),
            data.get("attribute"),
            data.get("frame_index"),
            data.get("operation"),
            data.get("direction"),
            data.get("to"),
            data.get("delta_x"),
            data.get("delta_y"),
            data.get("seconds"),
            data.get("timeout_ms"),
            steps_key,
        )

    @staticmethod
    def _primary_target_ref(action: Action) -> str | None:
        """返回动作的主要目标 ref，用于高亮与步骤记录。"""
        ref = getattr(action, "ref", None)
        if ref:
            return ref
        if isinstance(action, (ClickSequenceAction, BatchAction)):
            return next(
                (
                    step.ref
                    for step in action.steps
                    if getattr(step, "ref", None)
                ),
                None,
            )
        if isinstance(action, SolveCaptchaAction):
            return action.input_ref
        if isinstance(action, DragAction):
            return action.from_ref
        return None

    @staticmethod
    def _target_identity(
        element: ElementDescriptor | None,
    ) -> tuple | None:
        """返回元素跨快照稳定的身份，不包含会漂移的 ref。

        :param element: 元素描述符。
        :return: 身份元组；没有元素时为 ``None``。
        """
        if element is None:
            return None
        return (
            element.role,
            element.name,
            element.tag,
            element.xpath or element.css_path,
        )

    @staticmethod
    def _element_for(
        *,
        snapshot: PageSnapshot,
        ref: str | None,
    ) -> ElementDescriptor | None:
        if ref is None:
            return None
        for element in snapshot.elements:
            if element.ref == ref:
                return element
        raise ActionError(
            error_type=ErrorType.STALE_REF,
            message=f"ref {ref} 不在当前快照中，请基于最新元素列表重新选择",
        )

    async def _execute_with_overlay_retry(
        self,
        *,
        action: Action,
        snapshot: PageSnapshot,
    ) -> str:
        """点击被弹窗遮挡时，关闭非表单弹窗后重试一次。

        只对单次 click 生效，避免重试 batch/click_sequence 造成
        子动作重复执行。
        """
        try:
            return await self._execute(
                action=action,
                snapshot=snapshot,
            )
        except ActionError as error:
            if (
                not isinstance(action, ClickAction)
                or error.error_type is not ErrorType.COVERED
            ):
                raise
            dismissed = await self.driver.dismiss_overlays(max_count=3)
            if not dismissed:
                raise
            message = await self._execute(
                action=action,
                snapshot=snapshot,
            )
            return (
                f"{message or '成功'}；"
                f"已关闭 {len(dismissed)} 个弹窗后重试"
            )

    async def _execute(self, *, action: Action, snapshot: PageSnapshot) -> str:
        """执行一个具体动作，返回给模型的文本结果。"""
        if isinstance(action, OcrAction):
            return await self._execute_ocr(
                action=action,
                snapshot=snapshot,
            )
        if isinstance(action, SolveCaptchaAction):
            return await self._execute_solve_captcha(
                action=action,
                snapshot=snapshot,
            )
        if isinstance(action, NavigateAction):
            await self.driver.navigate(action.url)
            return ""
        if isinstance(action, ClickAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.click(
                element,
                force=action.force,
                dialog_text=action.dialog_text,
            )
            return ""
        if isinstance(action, FillAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.fill(element, action.text, submit=action.submit)
            return ""
        if isinstance(action, TypeAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.type_text(
                element,
                action.text,
                clear_first=action.clear_first,
                delay_ms=action.delay_ms,
            )
            return ""
        if isinstance(action, ClearAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.clear_input(element)
            return ""
        if isinstance(action, FocusAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.focus(element)
            return ""
        if isinstance(action, FocusAndClearAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.focus_and_clear(element)
            return ""
        if isinstance(action, EraseAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.erase(element, chars=action.chars)
            return ""
        if isinstance(action, UploadAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.upload(element, action.files)
            return f"已上传 {len(action.files)} 个文件"
        if isinstance(action, SelectAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.select(
                element,
                action.value,
                by=action.by,
                label=action.label,
                index=action.index,
            )
            return ""
        if isinstance(action, CheckAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.check(element, checked=action.checked)
            return ""
        if isinstance(action, HoverAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.hover(element)
            return ""
        if isinstance(action, LongPressAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.long_press(
                element,
                duration_ms=action.duration_ms,
            )
            return ""
        if isinstance(action, DoubleClickAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.double_click(element)
            return ""
        if isinstance(action, RightClickAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.right_click(element)
            return ""
        if isinstance(action, DragAction):
            from_element = self._element_for(
                snapshot=snapshot,
                ref=action.from_ref,
            )
            to_element = self._element_for(
                snapshot=snapshot,
                ref=action.to_ref,
            )
            if from_element is None or to_element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="拖拽源或目标不在当前快照中",
                )
            await self.driver.drag(
                from_element,
                to_element,
                duration_ms=action.duration_ms,
            )
            self._last_targets = [
                from_element.model_dump(),
                to_element.model_dump(),
            ]
            return ""
        if isinstance(action, SwipeAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.swipe(
                element=element,
                direction=action.direction,
                distance_percent=action.distance_percent,
                duration_ms=action.duration_ms,
            )
            return ""
        if isinstance(action, DismissOverlaysAction):
            dismissed = await self.driver.dismiss_overlays(
                max_count=action.max_count,
            )
            if not dismissed:
                return "未发现可关闭的非表单弹窗"
            texts = [
                str(item.get("text") or item.get("className") or "")
                for item in dismissed
            ]
            texts = [text for text in texts if text]
            suffix = f"：{' / '.join(texts[:3])}" if texts else ""
            return f"已关闭 {len(dismissed)} 个弹窗{suffix}"
        if isinstance(action, BatchAction):
            return await self._execute_batch(
                action=action,
                snapshot=snapshot,
            )
        if isinstance(action, ClickSequenceAction):
            self._last_targets = []
            before_url = self.driver.current_url
            for step in action.steps:
                element = None
                if step.ref:
                    element = self._element_for(
                        snapshot=snapshot,
                        ref=step.ref,
                    )
                    self._last_targets.append(element.model_dump())
                else:
                    self._last_targets.append({})
                if step.action == "click":
                    if element is None:
                        raise ActionError(
                            error_type=ErrorType.STALE_REF,
                            message="连续点击缺少目标元素",
                        )
                    await self.driver.click(
                        element,
                        wait_feedback=False,
                        dialog_text=step.dialog_text,
                    )
                elif step.action == "fill":
                    if element is None:
                        raise ActionError(
                            error_type=ErrorType.STALE_REF,
                            message="连续填写缺少目标元素",
                        )
                    await self.driver.fill(element, step.text)
                elif step.action == "type":
                    if element is None:
                        raise ActionError(
                            error_type=ErrorType.STALE_REF,
                            message="连续输入缺少目标元素",
                        )
                    await self.driver.type_text(element, step.text)
                elif step.action == "press_key":
                    await self.driver.press_key(
                        step.key,
                        element=element,
                        wait_feedback=False,
                    )
            await self.driver.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
            )
            return f"已执行 {len(action.steps)} 个连续动作"
        if isinstance(action, PressKeyAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.press_key(action.key, element=element)
            return ""
        if isinstance(action, ScrollAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.scroll(
                action.direction,
                element=element,
                to=action.to,
                delta_x=action.delta_x,
                delta_y=action.delta_y,
            )
            return ""
        if isinstance(action, HistoryAction):
            await self.driver.history(action.direction)
            return ""
        if isinstance(action, ReloadAction):
            await self.driver.reload()
            return ""
        if isinstance(action, TabsAction):
            return await self._execute_tabs(action=action)
        if isinstance(action, WaitAction):
            if action.kind == "seconds":
                await asyncio.sleep(max(0.0, action.seconds))
                return ""
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            await self.driver.wait_for(
                kind=action.kind,
                element=element,
                value=action.value,
                seconds=action.seconds,
                timeout_ms=action.timeout_ms,
            )
            return ""
        if isinstance(action, ReadAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            value = await self.driver.read(
                kind=action.kind,
                element=element,
                attribute=action.attribute,
                frame_index=action.frame_index,
            )
            return f"读取结果：{value}"
        if isinstance(action, ScreenshotAction):
            self._screenshot_counter += 1
            base_dir = self.trace_dir or (
                Path("traces") / self.task_id
            )
            name = action.name or f"manual_{self._screenshot_counter}"
            path = base_dir / "screenshots" / f"{name}.png"
            await self.driver.screenshot(
                path=path,
                full_page=action.full_page,
            )
            return f"截图已保存：{path}"
        if isinstance(action, EvalJsAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            value = await self.driver.eval_js(
                script=action.script,
                element=element,
            )
            return f"JS 结果：{value}"
        if isinstance(action, AssertAction):
            await self._evaluate_assertion(action=action, snapshot=snapshot)
            return "断言通过"
        if isinstance(action, ClickXYAction):
            await self.driver.click_xy(
                action.x,
                action.y,
                wait_feedback=True,
            )
            return ""
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"不支持的动作：{action.action}",
        )

    async def _ocr_image(self, image_base64: str) -> str:
        """调用 OCR 处理器并统一错误类型。"""
        if self.ocr_handler is None:
            raise ActionError(
                error_type=ErrorType.OCR_ERROR,
                message=(
                    "未配置 OCR 模型，请设置 OCR_MODEL 或 OPENAI_API_KEY"
                ),
            )
        try:
            return await self.ocr_handler.recognize(image_base64)
        except OcrError as error:
            detail = (
                f"{error.code}：{error.detail}"
                if error.detail
                else error.code
            )
            raise ActionError(
                error_type=ErrorType.OCR_ERROR,
                message=f"OCR 失败[{detail}]",
            ) from error

    async def _execute_ocr(
        self,
        *,
        action: OcrAction,
        snapshot: PageSnapshot,
    ) -> str:
        """对图片元素执行 OCR。"""
        if action.ref:
            element = self._element_for(
                snapshot=snapshot,
                ref=action.ref,
            )
            image = await self.driver.capture_element_screenshot_base64(
                element
            )
        elif action.selector or action.xpath:
            image = (
                await self.driver.capture_selector_screenshot_base64(
                    selector=action.selector,
                    xpath=action.xpath,
                )
            )
        else:
            raise ActionError(
                error_type=ErrorType.OCR_ERROR,
                message="ocr 需要 ref / selector / xpath 之一",
            )
        text = await self._ocr_image(image)
        return f"OCR 结果：{text}"

    async def _execute_solve_captcha(
        self,
        *,
        action: SolveCaptchaAction,
        snapshot: PageSnapshot,
    ) -> str:
        """识别输入框旁的图片并把结果填入输入框。"""
        input_element = self._element_for(
            snapshot=snapshot,
            ref=action.input_ref,
        )
        if action.image_ref:
            image_element = self._element_for(
                snapshot=snapshot,
                ref=action.image_ref,
            )
            image = await self.driver.capture_element_screenshot_base64(
                image_element
            )
        else:
            image = await self.driver.capture_captcha_image_base64(
                input_element
            )
        text = await self._ocr_image(image)
        captcha = sanitize_captcha(text)
        if (
            not captcha
            or len(captcha) > 20
            or not re.fullmatch(
                r"[A-Za-z0-9一-鿿]+",
                captcha,
            )
        ):
            raise ActionError(
                error_type=ErrorType.OCR_ERROR,
                message="OCR 结果不像验证码，未填入",
            )
        await self.driver.fill(input_element, captcha)
        return f"OCR 结果：{captcha}，已填入验证码输入框"

    async def _execute_batch(
        self,
        *,
        action: BatchAction,
        snapshot: PageSnapshot,
    ) -> str:
        """顺序执行批量动作，不逐步请求模型。

        子动作失败或目标失效时立即中止，并把失败序号返回给模型。
        """
        self._last_targets = []
        before_url = self.driver.current_url
        before_signature = await self.driver._quick_dom_signature()
        needs_feedback = False
        has_any_click = False
        for index, step in enumerate(action.steps, start=1):
            ref = getattr(step, "ref", None)
            element: ElementDescriptor | None = None
            if ref:
                try:
                    element = self._element_for(
                        snapshot=snapshot,
                        ref=ref,
                    )
                except ActionError as error:
                    raise ActionError(
                        error_type=error.error_type,
                        message=(
                            f"批量操作第 {index} 步"
                            f"（{step.action}）失败：{error.message}"
                        ),
                    ) from error
                self._last_targets.append(element.model_dump())
            else:
                self._last_targets.append({})
            try:
                await self._execute_batch_step(
                    step=step,
                    element=element,
                )
            except ActionError as error:
                raise ActionError(
                    error_type=error.error_type,
                    message=(
                        f"批量操作第 {index} 步"
                        f"（{step.action}）失败：{error.message}"
                    ),
                ) from error
            if isinstance(step, ClickAction) and element is not None:
                has_any_click = True
                needs_feedback = (
                    needs_feedback
                    or self.driver._is_submit_like(element)
                )
            if isinstance(step, FillAction) and step.submit:
                needs_feedback = True
            if (
                isinstance(step, PressKeyAction)
                and step.key.lower() == "enter"
            ):
                needs_feedback = True
        if needs_feedback:
            await self.driver.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
                before_signature=None,
            )
        elif has_any_click:
            await self.driver.wait_for_feedback(
                before_url=before_url,
                timeout_ms=(
                    settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS
                ),
                early_exit_on_dom_change=True,
                before_signature=before_signature,
            )
        return f"已执行 {len(action.steps)} 个批量动作"

    async def _execute_batch_step(
        self,
        *,
        step: Action,
        element: ElementDescriptor | None,
    ) -> None:
        """执行批量动作中的单个子动作。"""
        if isinstance(step, ClickAction):
            assert element is not None
            await self.driver.click(
                element,
                force=step.force,
                wait_feedback=False,
                dialog_text=step.dialog_text,
            )
            return
        if isinstance(step, FillAction):
            assert element is not None
            await self.driver.fill(
                element,
                step.text,
                submit=step.submit,
            )
            return
        if isinstance(step, TypeAction):
            assert element is not None
            await self.driver.type_text(
                element,
                step.text,
                clear_first=step.clear_first,
                delay_ms=step.delay_ms,
            )
            return
        if isinstance(step, ClearAction):
            assert element is not None
            await self.driver.clear_input(element)
            return
        if isinstance(step, CheckAction):
            assert element is not None
            await self.driver.check(
                element,
                checked=step.checked,
            )
            return
        if isinstance(step, SelectAction):
            assert element is not None
            await self.driver.select(
                element,
                value=step.value,
                by=step.by,
                label=step.label,
                index=step.index,
            )
            return
        if isinstance(step, HoverAction):
            assert element is not None
            await self.driver.hover(element)
            return
        if isinstance(step, PressKeyAction):
            await self.driver.press_key(
                step.key,
                element=element,
                wait_feedback=False,
            )
            return
        if isinstance(step, WaitAction):
            await self.driver.wait_for(
                kind=step.kind,
                element=element,
                value=step.value,
                seconds=step.seconds,
            )
            return
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"批量操作不支持的动作：{step.action}",
        )

    async def _execute_tabs(self, *, action: TabsAction) -> str:
        """执行标签页操作。"""
        if action.operation == "list":
            tabs = await self.driver.list_tabs()
            return "标签页：" + json.dumps(tabs, ensure_ascii=False)
        if action.operation == "new":
            page = await self.driver.new_tab(action.url)
            return f"已新建标签页：{page.url}"
        if action.operation == "switch":
            index = action.index if action.index is not None else 0
            await self.driver.switch_tab(index)
            return f"已切换到标签页 {index}"
        await self.driver.close_tab(action.index)
        return "已关闭标签页"

    def _set_assertion(
        self,
        *,
        kind: str,
        expected: Any,
        actual: Any,
        passed: bool,
    ) -> None:
        """写入断言账本。"""
        self._last_assertion = {
            "kind": kind,
            "expected": str(expected)[:500],
            "actual": str(actual)[:500],
            "status": "passed" if passed else "failed",
        }

    async def _evaluate_assertion(
        self,
        *,
        action: AssertAction,
        snapshot: PageSnapshot,
    ) -> None:
        """执行只读断言并记录断言账本。"""
        kind = action.kind
        if kind == "url_contains":
            expected = action.value or ""
            actual = self.driver.current_url
            passed = expected in actual
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"URL 不包含 {expected}：{actual}",
                )
            return
        if kind == "url_equals":
            expected = action.value or ""
            actual = self.driver.current_url
            passed = actual == expected
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"URL 不等于 {expected}：{actual}",
                )
            return
        if kind == "title_contains":
            expected = action.value or ""
            actual = await self.driver.page.title()
            passed = expected in actual
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"标题不包含 {expected}：{actual}",
                )
            return
        if kind in ("visible", "hidden"):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message=f"断言缺少目标元素：{action.ref}",
                )
            actual_visible = await self.driver.is_visible(element)
            passed = (
                actual_visible
                if kind == "visible"
                else not actual_visible
            )
            self._set_assertion(
                kind=kind,
                expected=kind == "visible",
                actual=actual_visible,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.NOT_VISIBLE,
                    message=f"元素 {action.ref} 可见性断言失败",
                )
            return
        if kind in ("text_contains", "text_equals"):
            expected = action.value or ""
            if action.ref:
                element = self._element_for(
                    snapshot=snapshot,
                    ref=action.ref,
                )
                if element is None:
                    raise ActionError(
                        error_type=ErrorType.STALE_REF,
                        message=f"断言缺少目标元素：{action.ref}",
                    )
                actual = await self.driver.read(
                    kind="text",
                    element=element,
                )
            else:
                actual = await self.driver.page.inner_text("body")
            passed = (
                expected in actual
                if kind == "text_contains"
                else actual == expected
            )
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"文本断言失败：期望 {expected}，实际 {actual}",
                )
            return
        if kind == "value_equals":
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="值断言缺少目标元素",
                )
            expected = action.value or ""
            actual = await self.driver.read(kind="value", element=element)
            passed = actual == expected
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"值断言失败：期望 {expected}，实际 {actual}",
                )
            return
        if kind == "checked":
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="勾选断言缺少目标元素",
                )
            expected = bool(action.checked)
            actual = await self.driver.is_checked(element)
            passed = actual == expected
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"勾选断言失败：期望 {expected}，实际 {actual}",
                )
            return
        if kind == "enabled":
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="可用性断言缺少目标元素",
                )
            actual = await self.driver.is_enabled(element)
            self._set_assertion(
                kind=kind,
                expected=True,
                actual=actual,
                passed=actual,
            )
            if not actual:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"元素 {action.ref} 不可用",
                )
            return
        if kind == "attribute_equals":
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="属性断言缺少目标元素",
                )
            if not action.attribute:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="属性断言缺少 attribute",
                )
            expected = action.value or ""
            actual = await self.driver.read(
                kind="attribute",
                element=element,
                attribute=action.attribute,
            )
            passed = actual == expected
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"属性断言失败：期望 {expected}，实际 {actual}",
                )
            return
        if kind == "count":
            expected_count = (
                action.expected if action.expected is not None else 0
            )
            actual_count = len(snapshot.elements)
            passed = actual_count == expected_count
            self._set_assertion(
                kind=kind,
                expected=expected_count,
                actual=actual_count,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"元素数量不符：期望 {expected_count}，"
                        f"实际 {actual_count}"
                    ),
                )
            return
        if kind == "alert_contains":
            expected = action.value or ""
            actual = await self.driver.read(kind="alerts")
            passed = expected in actual
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual or "无",
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"页面提示不包含 {expected}：{actual or '无'}",
                )
            return
        if kind == "alert_absent":
            actual = await self.driver.read(kind="alerts")
            passed = not actual.strip()
            self._set_assertion(
                kind=kind,
                expected="无提示",
                actual=actual or "无",
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"页面存在提示：{actual}",
                )
            return
        if kind == "no_error_alert":
            alerts = await self.driver.get_alerts()
            errors = [
                alert for alert in alerts if alert.level == "error"
            ]
            actual = "; ".join(alert.text for alert in errors) or "无"
            passed = not errors
            self._set_assertion(
                kind=kind,
                expected="无错误提示",
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"页面存在错误提示：{actual}",
                )
            return
        if kind in ("page_text_contains", "page_text_not_contains"):
            expected = action.value or ""
            actual = await self.driver.read(kind="text")
            passed = (
                expected in actual
                if kind == "page_text_contains"
                else expected not in actual
            )
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"页面正文断言失败：{kind} {expected}",
                )
            return
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知断言类型：{kind}",
        )

    async def _verify_finish(
        self,
        *,
        goal: str,
        action: FinishAction,
        snapshot: PageSnapshot,
    ) -> FinishVerdict:
        """用独立校验器核对 finish(success) 是否有真实证据。"""
        assert self.finish_checker is not None
        page_text = snapshot_text(snapshot)
        try:
            body_text = await self.driver.read(kind="text")
        except Exception as error:  # noqa: BLE001
            logger.debug("完成校验读取正文失败：{}", error)
            body_text = ""
        if body_text:
            page_text = f"{page_text}\n{body_text}"
        try:
            table_text = await self.driver.read(kind="table")
        except Exception as error:  # noqa: BLE001
            logger.debug("完成校验读取表格失败：{}", error)
            table_text = ""
        if table_text:
            page_text = f"{page_text}\n表格：\n{table_text}"
        return await self.finish_checker.check(
            goal=goal,
            summary=action.summary,
            steps=self.transcript.steps,
            url=snapshot.url,
            title=snapshot.title,
            page_text=page_text,
        )

    async def _detect_block_page(
        self,
        snapshot: PageSnapshot,
    ) -> BlockPageInfo | None:
        """检测反爬/安全验证页，必要时补充读取页面正文。"""
        if not settings.ARTEMIS_WEB_BLOCK_PAGE_DETECTION:
            return None
        info = detect_block_page(
            title=snapshot.title,
            url=snapshot.url,
            text=snapshot_text(snapshot),
        )
        if info is not None:
            return info
        try:
            page_text = await self.driver.read(kind="text")
        except Exception as error:  # noqa: BLE001
            logger.debug("读取页面正文失败，跳过反爬检测：{}", error)
            return None
        return detect_block_page(
            title=snapshot.title,
            url=snapshot.url,
            text=page_text,
        )

    @staticmethod
    def _perception_metadata(snapshot: PageSnapshot) -> dict:
        """提取可写入 trace 的感知元数据。"""
        return {
            "extraction_mode": snapshot.extraction_mode,
            "custom_js_sha256": snapshot.custom_js_sha256,
            "extracted_count": snapshot.extracted_count,
            "dropped_count": snapshot.dropped_count,
            "dropped_refs": snapshot.dropped_refs,
            "settle_timeout": snapshot.settle_timeout,
            "interactive_count": snapshot.interactive_count,
            "text_count": snapshot.text_count,
            "truncated_by_cap": snapshot.truncated_by_cap,
            "cap_interactive": snapshot.cap_interactive,
            "cap_text": snapshot.cap_text,
            "vision_used": snapshot.vision_used,
        }

    def _result(
        self,
        *,
        status: TaskStatus,
        summary: str,
        steps: int,
        error: str | None,
    ) -> RunResult:
        finished_at = time.time()
        usage = getattr(self.llm, "usage", {}) or {}
        duration_ms = (
            int((finished_at - self._started_at) * 1000)
            if self._started_at
            else 0
        )
        return RunResult(
            task_id=self.task_id,
            status=status,
            summary=summary,
            steps=steps,
            error=error,
            trace_dir=self.trace_dir,
            started_at=self._started_at,
            finished_at=finished_at,
            duration_ms=duration_ms,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            total_tokens=int(usage.get("total_tokens", 0)),
        )
