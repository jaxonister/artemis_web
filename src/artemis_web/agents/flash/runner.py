"""Flash 单循环执行器。

单模型完成「观察 → 决策 → 执行 → 自检」，不引入 Planner/Checker 多 Agent。
"""

import asyncio
import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Protocol

from pydantic import BaseModel

from artemis_web.agents.flash.context import build_step_prompt
from artemis_web.agents.flash.finish_checker import (
    FinishChecker,
    FinishVerdict,
)
from artemis_web.config.constants import (
    DEFAULT_FINISH_CHECK_INFRA_FAILURE_LIMIT,
    DEFAULT_FINISH_CHECK_MAX_REJECTIONS,
    DEFAULT_HUMAN_HANDOFF_TIMEOUT_SECONDS,
    DEFAULT_INVALID_SCROLL_HINT_LIMIT,
    DEFAULT_INVALID_SCROLL_REPEAT_LIMIT,
    DEFAULT_KEYBOARD_LOOP_LIMIT,
    DEFAULT_PARSE_FAILURE_LIMIT,
    DEFAULT_REPEATED_ACTION_LIMIT,
    DEFAULT_SAME_PARSE_ERROR_LIMIT,
    DEFAULT_STAGNATION_STEPS,
    DEFAULT_STEP_TIMEOUT_SECONDS,
    DEFAULT_TASK_MAX_STEPS,
    DEFAULT_TASK_TIMEOUT_SECONDS,
    ERROR_CODE_FINISH_CHECK_UNAVAILABLE,
    ERROR_CODE_INPUT_LOOP,
    ERROR_CODE_PARSE_CIRCUIT_OPEN,
    ERROR_CODE_STEP_TIMEOUT,
)
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import (
    ActionError,
    AlertDescriptor,
    ElementDescriptor,
    FrameDescriptor,
    PageSnapshot,
    ScrollResult,
)
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.prompts import (
    SYSTEM_PROMPT,
    format_alerts,
    format_frames,
)
from artemis_web.llm.schemas import (
    Action,
    AssertAction,
    BatchAction,
    CheckAction,
    ChooseAction,
    ClearAction,
    ClickAction,
    ClickSequenceAction,
    ClickXYAction,
    ClipboardAction,
    CookieAction,
    DateAction,
    DismissOverlaysAction,
    DoubleClickAction,
    DownloadAction,
    DragAction,
    DragXYAction,
    EraseAction,
    EvalJsAction,
    FillAction,
    FinishAction,
    FocusAction,
    FocusAndClearAction,
    HistoryAction,
    HoverAction,
    KeyDownAction,
    KeyUpAction,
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
    StorageAction,
    SwipeAction,
    TabsAction,
    TypeAction,
    UploadAction,
    ViewportAction,
    WaitAction,
    parse_actions,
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
    failure_scene: dict[str, Any] | None = None
    last_raw_output: str = ""
    parse_failure_stats: dict[str, Any] | None = None


class HumanHandoffRequired(Exception):
    """需要人工接管时抛出的信号。"""

    def __init__(self, *, message: str, steps: int) -> None:
        super().__init__(message)
        self.message = message
        self.steps = steps


class ActionParseCircuitOpen(Exception):
    """连续动作解析失败触发熔断。"""

    def __init__(self, *, summary: str) -> None:
        super().__init__(summary)
        self.summary = summary


@dataclass(slots=True)
class PendingFinishCheck:
    """待执行的 finish(success) 完成校验信息。"""

    action: FinishAction
    goal: str
    snapshot: PageSnapshot
    step_index: int
    step_started_at: float
    from_split: bool = False


@dataclass(slots=True)
class StepOutcome:
    """单步执行结果：终止结果、继续下一轮或待完成校验。"""

    result: RunResult | None = None
    last_result: str | None = None
    pending_finish: PendingFinishCheck | None = None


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
        step_timeout_seconds: float = DEFAULT_STEP_TIMEOUT_SECONDS,
        finish_check_timeout_seconds: float | None = None,
        step_callback: Callable[[StepRecord], None] | None = None,
    ) -> None:
        self.driver = driver
        self.llm = llm
        self.max_steps = max_steps
        self.task_timeout_seconds = task_timeout_seconds
        self.step_timeout_seconds = step_timeout_seconds
        self.finish_check_timeout_seconds = (
            finish_check_timeout_seconds
            if finish_check_timeout_seconds is not None
            else settings.ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS
        )
        self._step_callback = step_callback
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
        self._finish_infrastructure_failures = 0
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
        self._pending_actions: list[Action] = []
        self._split_total = 0
        self._split_position = 0
        self._split_results: list[str] = []
        self._repeated_key: tuple | None = None
        self._repeated_count = 0
        self._invalid_scroll_key: tuple | None = None
        self._invalid_scroll_streak = 0
        self._invalid_scroll_direction: str | None = None
        self._invalid_scroll_same_direction_count = 0
        self._last_scroll_result: ScrollResult | None = None
        self._failed_action_key: tuple | None = None
        self._failed_action_count = 0
        self._key_loop_count = 0
        self._key_loop_last_key = ""
        self._parse_consecutive_failures = 0
        self._parse_same_category = ""
        self._parse_same_category_streak = 0
        self._parse_failure_stats: dict[str, Any] = {
            "total": 0,
            "consecutive": 0,
            "categories": {},
        }
        self._last_raw_output = ""
        self._current_action_dump: dict | None = None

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
            return build_ocr_handler(
                session_id=getattr(llm, "session_id", None),
            )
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
        self._repeated_key = None
        self._repeated_count = 0
        self._reset_invalid_scroll_state()
        self._last_scroll_result = None
        self._failed_action_key = None
        self._failed_action_count = 0
        self._key_loop_count = 0
        self._key_loop_last_key = ""
        self._progress_key = None
        self._progress_count = 0
        self._pending_actions = []
        self._split_total = 0
        self._split_position = 0
        self._split_results = []
        self._finish_infrastructure_failures = 0

        last_result = ""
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
            remaining_task = self.task_timeout_seconds - (
                time.monotonic() - started_at
            )
            if remaining_task <= 0:
                return self._result(
                    status=TaskStatus.FAILED,
                    summary="任务执行超时",
                    steps=step_index - 1,
                    error="timeout",
                )

            task_limited = remaining_task <= self.step_timeout_seconds
            step_budget = (
                min(self.step_timeout_seconds, remaining_task)
                if self.task_timeout_seconds > 0
                else self.step_timeout_seconds
            )
            step_started_at = time.time()
            self._current_action_dump = None
            step_deadline = time.monotonic() + step_budget
            timeout_ctx = asyncio.timeout(step_budget)
            try:
                async with timeout_ctx:
                    outcome = await self._run_step(
                        goal=goal,
                        step_index=step_index,
                        step_started_at=step_started_at,
                        last_result=last_result,
                        step_deadline=step_deadline,
                        timeout_ctx=timeout_ctx,
                    )
            except TimeoutError:
                if not timeout_ctx.expired():
                    raise
                self._pending_actions.clear()
                self._split_total = 0
                self._split_position = 0
                if task_limited:
                    return self._result(
                        status=TaskStatus.FAILED,
                        summary="任务执行超时",
                        steps=step_index - 1,
                        error="timeout",
                    )
                summary = (
                    "单步执行超时（超过 "
                    f"{self.step_timeout_seconds:g} 秒）"
                )
                self._record_timeout_step(
                    step_index=step_index,
                    step_started_at=step_started_at,
                    message=summary,
                )
                return self._result(
                    status=TaskStatus.FAILED,
                    summary=summary,
                    steps=step_index,
                    error=ERROR_CODE_STEP_TIMEOUT,
                )
            if outcome.pending_finish is not None:
                finish_outcome = await self._run_pending_finish(
                    pending=outcome.pending_finish,
                    task_started_at=started_at,
                )
                if finish_outcome.result is not None:
                    return finish_outcome.result
                if finish_outcome.last_result is not None:
                    last_result = finish_outcome.last_result
                continue
            if outcome.result is not None:
                return outcome.result
            if outcome.last_result is not None:
                last_result = outcome.last_result

    async def _run_step(
        self,
        *,
        goal: str,
        step_index: int,
        step_started_at: float,
        last_result: str,
        step_deadline: float | None = None,
        timeout_ctx: Any = None,
    ) -> StepOutcome:
        """执行单个步骤（快照、决策、动作与记录）。"""
        snapshot_started = time.monotonic()
        try:
            if step_deadline is not None:
                snapshot = await self.driver.snapshot(
                    deadline=step_deadline
                )
            else:
                snapshot = await self.driver.snapshot()
        except CustomJsError as error:
            block_info = getattr(error, "block_page", None)
            if block_info is not None:
                return StepOutcome(
                    result=await self._block_page_failure(
                        step_index=step_index,
                        step_started_at=step_started_at,
                        block_info=block_info,
                        snapshot=None,
                    )
                )
            failure_scene = await self._save_failure_scene(error=error)
            detail = (
                f"{error.code}: {error.detail}"
                if error.detail
                else error.code
            )
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        f"过滤器失败：{detail}"
                        f"{self._failure_scene_note(failure_scene)}"
                    ),
                    steps=step_index - 1,
                    error=ErrorType.CUSTOM_JS_ERROR.value,
                    failure_scene=failure_scene,
                )
            )
        except Exception as error:  # noqa: BLE001
            block_info = getattr(error, "block_page", None)
            if block_info is not None:
                return StepOutcome(
                    result=await self._block_page_failure(
                        step_index=step_index,
                        step_started_at=step_started_at,
                        block_info=block_info,
                        snapshot=None,
                    )
                )
            failure_scene = await self._save_failure_scene(error=error)
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        f"快照失败：{error}"
                        f"{self._failure_scene_note(failure_scene)}"
                    ),
                    steps=step_index - 1,
                    error=ErrorType.UNKNOWN.value,
                    failure_scene=failure_scene,
                )
            )
        snapshot_ms = int(
            (time.monotonic() - snapshot_started) * 1000
        )
        block_info = await self._detect_block_page(snapshot)
        if block_info is not None:
            return StepOutcome(
                result=await self._block_page_failure(
                    step_index=step_index,
                    step_started_at=step_started_at,
                    block_info=block_info,
                    snapshot=snapshot,
                )
            )
        if self.task_memory is not None:
            self.task_memory.reconcile(
                snapshot=snapshot,
                step_index=step_index,
            )

        # 无进展判定基于“下一次观察”的快照：此时观察到的状态是上一步
        # 动作执行后的结果。首次观察计数为 0；之后每次观察到相同快照
        # 累加 1，连续达到阈值即判定无进展。这样第 N 步动作即使改变了
        # 页面，也会在下一步观察到新快照时重置计数，不会被旧快照误杀。
        progress_key = self._snapshot_progress_key(snapshot)
        if progress_key != self._progress_key:
            self._progress_key = progress_key
            self._progress_count = 0
            self._reset_invalid_scroll_state()
        else:
            self._progress_count += 1
        if (
            self.stagnation_steps > 0
            and self._progress_count >= self.stagnation_steps
        ):
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "任务无进展：页面连续 "
                        f"{self.stagnation_steps} 步未变化"
                        f"{self._alert_summary_suffix(snapshot.alerts)}"
                    ),
                    steps=step_index - 1,
                    error="no_progress",
                )
            )

        from_split = False
        split_total = self._split_total
        split_position = 0
        images: list[str] = []
        llm_ms = 0
        if self._pending_actions:
            action = self._pending_actions.pop(0)
            self._split_position += 1
            from_split = True
            split_total = self._split_total
            split_position = self._split_position
            snapshot.vision_used = False
        else:
            images = await self._build_vision_images(
                snapshot=snapshot,
                last_action_name=self._last_action_name,
            )
            snapshot.vision_used = bool(images)
            llm_started = time.monotonic()
            try:
                actions = await self._ask_action(
                    goal=goal,
                    snapshot=snapshot,
                    last_result=last_result,
                    images=images,
                )
            except ActionParseCircuitOpen as error:
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary=error.summary,
                        steps=step_index - 1,
                        error=ERROR_CODE_PARSE_CIRCUIT_OPEN,
                    )
                )
            except Exception as error:  # noqa: BLE001
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary=f"LLM 调用失败：{error}",
                        steps=step_index - 1,
                        error=ErrorType.LLM_ERROR.value,
                    )
                )
            llm_ms = int((time.monotonic() - llm_started) * 1000)
            if actions is None:
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary="模型输出连续无法解析",
                        steps=step_index - 1,
                        error="llm_parse_error",
                    )
                )
            if len(actions) > 1:
                self._pending_actions = actions[1:]
                self._split_total = len(actions)
                self._split_position = 1
                self._split_results = []
                action = actions[0]
                from_split = True
                split_total = self._split_total
                split_position = 1
            else:
                self._split_total = 0
                self._split_position = 0
                action = actions[0]

        self._current_action_dump = action.model_dump()
        self._last_action_name = action.action
        if isinstance(action, FinishAction):
            if action.status == "success" and self.finish_checker is not None:
                # 完成校验移出普通单步超时，由主循环按独立超时执行。
                return StepOutcome(
                    pending_finish=PendingFinishCheck(
                        action=action,
                        goal=goal,
                        snapshot=snapshot,
                        step_index=step_index,
                        step_started_at=step_started_at,
                        from_split=from_split,
                    )
                )
            return await self._handle_finish_action(
                action=action,
                goal=goal,
                snapshot=snapshot,
                step_index=step_index,
                step_started_at=step_started_at,
                from_split=from_split,
            )
        if isinstance(action, RequestHumanAction):
            self._pending_actions.clear()
            self._split_total = 0
            self._split_position = 0
            self._split_results = []
            return await self._handle_request_human(
                action=action,
                snapshot=snapshot,
                step_index=step_index,
                step_started_at=step_started_at,
                timeout_ctx=timeout_ctx,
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
        if isinstance(action, ScrollAction):
            scroll_direction = self._scroll_effective_direction(action)
            scroll_key = self._scroll_target_key(
                action=action,
                target_element=target_element,
            )
            if (
                self._invalid_scroll_key == scroll_key
                and self._invalid_scroll_direction == scroll_direction
                and self._invalid_scroll_same_direction_count
                >= DEFAULT_INVALID_SCROLL_REPEAT_LIMIT
            ):
                self._pending_actions.clear()
                self._split_total = 0
                self._split_position = 0
                self._split_results = []
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary=(
                            "检测到重复动作，疑似死循环："
                            "同方向无效滚动已连续 "
                            f"{self._invalid_scroll_same_direction_count} 次"
                            f"{self._alert_summary_suffix(snapshot.alerts)}"
                        ),
                        steps=step_index - 1,
                        error="repeated_action",
                    )
                )
        if action_key == self._repeated_key and action_key[1] is not None:
            self._repeated_count += 1
        else:
            self._repeated_key = action_key
            self._repeated_count = 1
        if (
            not isinstance(action, ScrollAction)
            and action_key[1] is not None
            and self._repeated_count >= DEFAULT_REPEATED_ACTION_LIMIT
        ):
            self._pending_actions.clear()
            self._split_total = 0
            self._split_position = 0
            self._split_results = []
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "检测到重复动作，疑似死循环"
                        f"{self._alert_summary_suffix(snapshot.alerts)}"
                    ),
                    steps=step_index - 1,
                    error="repeated_action",
                )
            )
        if self._is_untargeted_keyboard_action(action):
            self._key_loop_count += 1
            self._key_loop_last_key = str(
                getattr(action, "key", "") or ""
            )
        else:
            self._key_loop_count = 0
            self._key_loop_last_key = ""
        if self._key_loop_count >= DEFAULT_KEYBOARD_LOOP_LIMIT:
            self._pending_actions.clear()
            self._split_total = 0
            self._split_position = 0
            self._split_results = []
            key_hint = (
                f"（最后按键：{self._key_loop_last_key}）"
                if self._key_loop_last_key
                else ""
            )
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "检测到连续无目标键盘输入循环："
                        f"连续 {self._key_loop_count} 次未指定 ref 的键盘输入"
                        f"{key_hint}，请先聚焦有效元素或改用其他动作"
                        f"{self._alert_summary_suffix(snapshot.alerts)}"
                    ),
                    steps=step_index - 1,
                    error=ERROR_CODE_INPUT_LOOP,
                )
            )

        self._last_assertion = None
        self._last_targets = []
        self._last_scroll_result = None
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
            self._last_error_type = error.error_type.value
            if from_split:
                step_message = (
                    f"失败[{error.error_type.value}]：批量拆分第 "
                    f"{split_position}/{split_total} 步"
                    f"（{action.action}）失败：{error.message}"
                )
            else:
                step_message = (
                    f"失败[{error.error_type.value}]：{error.message}"
                )
            if isinstance(action, BatchAction) or from_split:
                failure_scene = await self._save_failure_scene(error=error)
                step_message += self._failure_scene_note(failure_scene)

        feedback_alerts = self.driver.last_alerts
        feedback_text = format_alerts(feedback_alerts)
        if feedback_text:
            step_message = f"{step_message}；{feedback_text}"
        dialog_events = getattr(self.driver, "dialog_events", [])
        if len(dialog_events) > self._dialog_event_count:
            new_events = dialog_events[self._dialog_event_count :]
            self._dialog_event_count = len(dialog_events)
            dialog_text = "；".join(
                f"对话框({event.get('type', '')}"
                + (
                    f"/{event.get('action')}"
                    if event.get("action")
                    else ""
                )
                + f"): {str(event.get('message', ''))[:300]}"
                for event in new_events
            )
            if dialog_text:
                step_message = f"{step_message}；{dialog_text}"
        step_alerts = feedback_alerts or snapshot.alerts
        warning_texts = self._error_warning_texts(step_alerts)
        missing_warning_texts = [
            text for text in warning_texts if text not in step_message
        ]
        if missing_warning_texts:
            step_message += (
                "；页面警告：" + "；".join(missing_warning_texts[:3])
            )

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

        if (
            isinstance(action, ScrollAction)
            and not skipped
            and self._last_scroll_result is not None
        ):
            if self._last_scroll_result.is_applied:
                self._reset_invalid_scroll_state()
            else:
                scroll_hint = self._record_invalid_scroll(
                    action=action,
                    target_element=target_element,
                )
                if scroll_hint:
                    step_message = f"{step_message}；{scroll_hint}"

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
        self._record_step(
            StepRecord(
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

        if from_split:
            self._split_results.append(
                f"第 {split_position}/{split_total} 步"
                f"（{action.action}）：{step_message}"
            )
            if step_status == "error":
                self._pending_actions.clear()
                split_summary = "\n".join(self._split_results)
                self._split_total = 0
                self._split_position = 0
                self._split_results = []
                return StepOutcome(last_result=split_summary)
            if not self._pending_actions:
                split_summary = "\n".join(self._split_results)
                self._split_total = 0
                self._split_position = 0
                self._split_results = []
                return StepOutcome(last_result=split_summary)
            return StepOutcome(last_result=None)

        if step_status == "error":
            if action_key == self._failed_action_key:
                self._failed_action_count += 1
            else:
                self._failed_action_key = action_key
                self._failed_action_count = 1
            if (
                action_key[1] is None
                and self._failed_action_count
                >= DEFAULT_REPEATED_ACTION_LIMIT
            ):
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary=(
                            "检测到同一动作连续失败，疑似失败循环："
                            f"{action.action}"
                            f"{self._alert_summary_suffix(step_alerts)}"
                        ),
                        steps=step_index,
                        error="repeated_action",
                    )
                )
        else:
            self._failed_action_key = None
            self._failed_action_count = 0

        return StepOutcome(last_result=step_message)

    async def _handle_finish_action(
        self,
        *,
        action: FinishAction,
        goal: str,
        snapshot: PageSnapshot,
        step_index: int,
        step_started_at: float,
        from_split: bool,
        timings: dict[str, Any] | None = None,
    ) -> StepOutcome:
        """最终记录 finish 动作（无完成校验时直接结束任务）。"""
        return await self._finalize_finish_action(
            action=action,
            snapshot=snapshot,
            step_index=step_index,
            step_started_at=step_started_at,
            timings=timings,
        )

    async def _finalize_finish_action(
        self,
        *,
        action: FinishAction,
        snapshot: PageSnapshot,
        step_index: int,
        step_started_at: float,
        timings: dict[str, Any] | None = None,
    ) -> StepOutcome:
        """写入 finish 步骤记录并返回任务最终结果。"""
        status = (
            TaskStatus.SUCCESS
            if action.status == "success"
            else TaskStatus.FAILED
        )
        self._record_step(
            StepRecord(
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
                timings=timings or {},
                elements=[
                    element.model_dump()
                    for element in snapshot.elements
                ],
            )
        )
        return StepOutcome(
            result=self._result(
                status=status,
                summary=action.summary,
                steps=step_index,
                error=None,
            )
        )

    def _clear_split_finish_state(self, *, from_split: bool) -> None:
        """完成校验被拦截时清理批量拆分剩余动作。"""
        if not from_split:
            return
        self._pending_actions.clear()
        self._split_total = 0
        self._split_position = 0
        self._split_results = []

    async def _run_pending_finish(
        self,
        *,
        pending: PendingFinishCheck,
        task_started_at: float,
    ) -> StepOutcome:
        """在普通单步超时之外执行完成校验。

        专用超时取 ``min(完成校验超时配置, 任务剩余时间)``；校验超时或
        不可用时按基础设施失败处理，不抛 ``step_timeout``。
        """
        action = pending.action
        snapshot = pending.snapshot
        step_index = pending.step_index
        remaining_task: float | None = None
        if self.task_timeout_seconds > 0:
            remaining_task = self.task_timeout_seconds - (
                time.monotonic() - task_started_at
            )
            if remaining_task <= 0:
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary="任务执行超时",
                        steps=step_index - 1,
                        error="timeout",
                    )
                )
        finish_budget = self.finish_check_timeout_seconds
        if remaining_task is not None:
            finish_budget = min(finish_budget, remaining_task)
        is_task_limited = (
            remaining_task is not None
            and remaining_task <= self.finish_check_timeout_seconds
        )
        verification_started = time.monotonic()
        timeout_cm = asyncio.timeout(finish_budget)
        try:
            async with timeout_cm:
                verdict = await self._verify_finish(
                    goal=pending.goal,
                    action=action,
                    snapshot=snapshot,
                )
        except TimeoutError:
            if not timeout_cm.expired():
                raise
            duration_ms = int(
                (time.monotonic() - verification_started) * 1000
            )
            logger.warning(
                "完成校验超时：step={} duration_ms={} timeout_seconds={:g}",
                step_index,
                duration_ms,
                finish_budget,
            )
            if is_task_limited or (
                self.task_timeout_seconds > 0
                and time.monotonic() - task_started_at
                >= self.task_timeout_seconds
            ):
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary="任务执行超时",
                        steps=step_index - 1,
                        error="timeout",
                    )
                )
            return await self._handle_finish_infra_failure(
                pending=pending,
                reason=f"完成校验超时（超过 {finish_budget:g} 秒）",
                duration_ms=duration_ms,
            )
        finish_check_ms = int(
            (time.monotonic() - verification_started) * 1000
        )
        logger.info(
            "完成校验完成：step={} duration_ms={} completed={}",
            step_index,
            finish_check_ms,
            verdict.completed,
        )
        timings = {"finish_check_ms": finish_check_ms}
        if verdict.is_infrastructure_error:
            return await self._handle_finish_infra_failure(
                pending=pending,
                reason=verdict.reason or "完成校验不可用",
                duration_ms=finish_check_ms,
            )
        self._finish_infrastructure_failures = 0
        if not verdict.completed:
            self._finish_rejections += 1
            reason = verdict.reason or "未提供完成证据"
            message = f"完成校验未通过：{reason}"
            if verdict.missing:
                message += "；缺少：" + "；".join(verdict.missing)
            self._record_step(
                StepRecord(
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
                    started_at=pending.step_started_at,
                    duration_ms=int(
                        (time.time() - pending.step_started_at) * 1000
                    ),
                    timings=timings,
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
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary=f"任务完成校验未通过：{reason}",
                        steps=step_index,
                        error="finish_unverified",
                    )
                )
            self._clear_split_finish_state(
                from_split=pending.from_split
            )
            return StepOutcome(
                last_result=(
                    f"{message}。请继续执行任务，不要直接 finish。"
                )
            )
        return await self._finalize_finish_action(
            action=action,
            snapshot=snapshot,
            step_index=step_index,
            step_started_at=pending.step_started_at,
            timings=timings,
        )

    async def _handle_finish_infra_failure(
        self,
        *,
        pending: PendingFinishCheck,
        reason: str,
        duration_ms: int,
    ) -> StepOutcome:
        """处理完成校验基础设施失败（超时/不可用）。

        不计入业务证据不足的拒绝次数；首次失败返回提示允许模型再次
        finish 重试，连续失败达到阈值时以专用错误码结束任务。
        """
        self._finish_infrastructure_failures += 1
        step_index = pending.step_index
        snapshot = pending.snapshot
        message = f"完成校验超时/不可用：{reason}"
        self._record_step(
            StepRecord(
                index=step_index,
                action={
                    "action": "finish_check",
                    "completed": False,
                    "reason": reason,
                    "unavailable": True,
                },
                status="error",
                message=message,
                before_url=snapshot.url,
                after_url=self.driver.current_url,
                screenshot_base64=(
                    await self._capture_screenshot()
                ),
                perception=self._perception_metadata(snapshot),
                started_at=pending.step_started_at,
                duration_ms=int(
                    (time.time() - pending.step_started_at) * 1000
                ),
                timings={"finish_check_ms": duration_ms},
                elements=[
                    element.model_dump()
                    for element in snapshot.elements
                ],
            )
        )
        logger.warning(
            "完成校验基础设施失败 {}/{}：step={} duration_ms={} reason={}",
            self._finish_infrastructure_failures,
            DEFAULT_FINISH_CHECK_INFRA_FAILURE_LIMIT,
            step_index,
            duration_ms,
            reason,
        )
        if (
            self._finish_infrastructure_failures
            >= DEFAULT_FINISH_CHECK_INFRA_FAILURE_LIMIT
        ):
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=f"完成校验不可用：{reason}",
                    steps=step_index,
                    error=ERROR_CODE_FINISH_CHECK_UNAVAILABLE,
                )
            )
        self._clear_split_finish_state(from_split=pending.from_split)
        return StepOutcome(
            last_result=(
                f"{message}。请稍后再次调用 finish 重试完成校验。"
            )
        )

    async def _handle_request_human(
        self,
        *,
        action: RequestHumanAction,
        snapshot: PageSnapshot,
        step_index: int,
        step_started_at: float,
        timeout_ctx: Any = None,
    ) -> StepOutcome:
        """处理人工接管请求。"""
        message = action.message or "需要人工接管"
        if getattr(self.driver, "is_headless", False):
            self._record_step(
                StepRecord(
                    index=step_index,
                    action=action.model_dump(),
                    status="error",
                    message="当前为无头模式，无法人工接管",
                    before_url=snapshot.url,
                    after_url=self.driver.current_url,
                    screenshot_base64=await self._capture_screenshot(),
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
            return StepOutcome(
                result=self._result(
                    status=TaskStatus.FAILED,
                    summary=(
                        "当前为无头模式，无法人工接管；"
                        "请使用 --takeover 重新启动"
                    ),
                    steps=step_index,
                    error="human_handoff_headless",
                )
            )
        self._record_step(
            StepRecord(
                index=step_index,
                action=action.model_dump(),
                status="waiting",
                message=message,
                before_url=snapshot.url,
                after_url=self.driver.current_url,
                screenshot_base64=await self._capture_screenshot(),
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
            if timeout_ctx is not None:
                # 人工等待使用独立的 human_timeout_seconds，不被单步超时截断。
                try:
                    timeout_ctx.reschedule(
                        asyncio.get_running_loop().time()
                        + max(
                            self.human_timeout_seconds,
                            self.step_timeout_seconds,
                        )
                        + 5
                    )
                except Exception:  # noqa: BLE001
                    pass
            try:
                await self.human_handler.wait_for_human(
                    task_id=self.task_id,
                    message=message,
                    timeout_seconds=self.human_timeout_seconds,
                )
            except TimeoutError:
                return StepOutcome(
                    result=self._result(
                        status=TaskStatus.FAILED,
                        summary="人工接管超时",
                        steps=step_index,
                        error="human_handoff_timeout",
                    )
                )
            return StepOutcome(last_result="人工已接管并恢复")
        raise HumanHandoffRequired(
            message=message,
            steps=step_index,
        )

    async def _block_page_failure(
        self,
        *,
        step_index: int,
        step_started_at: float,
        block_info: BlockPageInfo,
        snapshot: PageSnapshot | None,
    ) -> RunResult:
        """记录反爬页面步骤并返回失败结果。"""
        elements = (
            [element.model_dump() for element in snapshot.elements]
            if snapshot is not None
            else []
        )
        before_url = snapshot.url if snapshot is not None else ""
        try:
            after_url = self.driver.current_url
        except Exception:  # noqa: BLE001
            after_url = ""
        self._record_step(
            StepRecord(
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
                before_url=before_url,
                after_url=after_url,
                screenshot_base64=await self._capture_screenshot(),
                perception=(
                    self._perception_metadata(snapshot)
                    if snapshot is not None
                    else {}
                ),
                started_at=step_started_at,
                duration_ms=int(
                    (time.time() - step_started_at) * 1000
                ),
                elements=elements,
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

    def _record_step(self, record: StepRecord) -> None:
        """写入 transcript，并在配置回调时立即增量落盘。"""
        self.transcript.add_step(record=record)
        if self._step_callback is None:
            return
        try:
            self._step_callback(record)
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "步骤增量落盘失败，已忽略：step={}, error={}",
                record.index,
                error,
            )

    def _record_timeout_step(
        self,
        *,
        step_index: int,
        step_started_at: float,
        message: str,
    ) -> None:
        """记录单步超时步骤（不执行任何异步操作）。"""
        try:
            current_url = self.driver.current_url
        except Exception:  # noqa: BLE001
            current_url = ""
        action = self._current_action_dump or {
            "action": "step_timeout",
            "step_timeout_seconds": self.step_timeout_seconds,
        }
        self._record_step(
            StepRecord(
                index=step_index,
                action=action,
                status="error",
                message=message,
                before_url=current_url,
                after_url=current_url,
                started_at=step_started_at,
                duration_ms=int(
                    (time.time() - step_started_at) * 1000
                ),
            )
        )

    async def _capture_screenshot(self) -> str:
        """截取当前页面作为步骤截图，失败时返回空串。"""
        try:
            return await self.driver.capture_screenshot_base64()
        except Exception as error:  # noqa: BLE001
            logger.debug("步骤截图失败，已跳过：{}", error)
            return ""

    async def _save_failure_scene(
        self,
        *,
        error: Exception,
    ) -> dict[str, Any]:
        """优先复用驱动保存的失败现场，否则补充采集一次。"""
        cached = getattr(error, "failure_scene", None)
        if isinstance(cached, dict) and cached:
            return cached
        capture = getattr(self.driver, "capture_failure_scene", None)
        if not callable(capture):
            return {}
        try:
            scene = await capture(task_dir=self.trace_dir)
        except Exception as capture_error:  # noqa: BLE001
            logger.warning("保存失败现场失败：{}", capture_error)
            return {}
        return scene if isinstance(scene, dict) else {}

    @staticmethod
    def _failure_scene_note(failure_scene: dict[str, Any] | None) -> str:
        """生成失败现场路径提示，便于在状态与日志中定位证据。"""
        if not failure_scene:
            return ""
        paths = [
            str(failure_scene.get(key) or "").strip()
            for key in ("screenshot", "dom_html")
        ]
        paths = [path for path in paths if path]
        if not paths:
            return ""
        return f"；失败现场：{'，'.join(paths)}"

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
    ) -> list[Action] | None:
        """请求并解析下一步动作，失败时带精简修复提示重试并熔断。"""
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
        for _ in range(DEFAULT_PARSE_FAILURE_LIMIT):
            raw_action: Any = None
            try:
                raw_action = await self.llm.complete_json(
                    system=SYSTEM_PROMPT,
                    user=user_prompt,
                    images=images,
                )
                actions = parse_actions(raw_action)
                self._reset_parse_failure_streak()
                return actions
            except ActionParseError as error:
                self._record_parse_failure(
                    error=error,
                    raw_action=raw_action,
                )
                logger.warning(
                    "动作解析失败：{}；模型输出={}",
                    error,
                    str(raw_action)[:800] if raw_action is not None else "",
                )
                if self._is_parse_circuit_open():
                    raise ActionParseCircuitOpen(
                        summary=self._parse_circuit_summary()
                    ) from error
                user_prompt = (
                    f"{user_prompt}\n\n上一次输出不合法：{error}\n"
                    "请只输出一个合法动作 JSON。"
                )
        return None

    def _record_parse_failure(
        self,
        *,
        error: ActionParseError,
        raw_action: Any,
    ) -> None:
        """累计解析失败统计并保存最后原始输出。"""
        category = error.category or str(error)[:80]
        self._parse_consecutive_failures += 1
        if category == self._parse_same_category:
            self._parse_same_category_streak += 1
        else:
            self._parse_same_category = category
            self._parse_same_category_streak = 1
        stats = self._parse_failure_stats
        stats["total"] = int(stats.get("total", 0)) + 1
        stats["consecutive"] = self._parse_consecutive_failures
        categories = stats.setdefault("categories", {})
        categories[category] = int(categories.get(category, 0)) + 1
        if raw_action is not None:
            if isinstance(raw_action, str):
                raw_text = raw_action
            else:
                try:
                    raw_text = json.dumps(
                        raw_action,
                        ensure_ascii=False,
                    )
                except Exception:  # noqa: BLE001
                    raw_text = str(raw_action)
            self._last_raw_output = raw_text[:4000]

    def _reset_parse_failure_streak(self) -> None:
        """解析成功后重置连续失败计数（保留累计统计）。"""
        self._parse_consecutive_failures = 0
        self._parse_same_category = ""
        self._parse_same_category_streak = 0
        self._parse_failure_stats["consecutive"] = 0

    def _is_parse_circuit_open(self) -> bool:
        """判断是否达到连续解析失败熔断阈值。"""
        return (
            self._parse_consecutive_failures
            >= DEFAULT_PARSE_FAILURE_LIMIT
            or self._parse_same_category_streak
            >= DEFAULT_SAME_PARSE_ERROR_LIMIT
        )

    def _parse_circuit_summary(self) -> str:
        """构造解析熔断摘要。"""
        categories = self._parse_failure_stats.get("categories", {})
        top_categories = "、".join(
            f"{name}×{count}"
            for name, count in sorted(
                categories.items(),
                key=lambda item: int(item[1]),
                reverse=True,
            )[:3]
        )
        summary = (
            "动作解析连续失败，已熔断："
            f"连续失败 {self._parse_consecutive_failures} 次，"
            f"同类错误（{self._parse_same_category or '无'}）连续 "
            f"{self._parse_same_category_streak} 次"
        )
        if top_categories:
            summary += f"；错误统计：{top_categories}"
        if self._last_raw_output:
            summary += f"；最后原始输出：{self._last_raw_output[:200]}"
        return summary

    def _parse_failure_stats_snapshot(self) -> dict[str, Any] | None:
        """返回解析失败统计副本；无失败时返回 None。"""
        if not self._parse_failure_stats.get("total"):
            return None
        return {
            "total": int(self._parse_failure_stats.get("total", 0)),
            "consecutive": int(
                self._parse_failure_stats.get("consecutive", 0)
            ),
            "categories": dict(
                self._parse_failure_stats.get("categories", {})
            ),
        }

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
    def _is_untargeted_keyboard_action(action: Action) -> bool:
        """判断动作是否为未指定目标的键盘输入。"""
        if isinstance(action, (KeyDownAction, KeyUpAction)):
            return True
        if isinstance(action, PressKeyAction):
            return not bool(action.ref)
        return False

    @staticmethod
    def _error_warning_texts(
        alerts: list[AlertDescriptor] | list[dict] | None,
    ) -> list[str]:
        """提取页面错误/警告文本（去重并压缩空白）。"""
        texts: list[str] = []
        for alert in alerts or []:
            level = (
                alert.get("level", "")
                if isinstance(alert, dict)
                else getattr(alert, "level", "")
            )
            if str(level).lower() not in {"error", "warning"}:
                continue
            raw_text = (
                alert.get("text", "")
                if isinstance(alert, dict)
                else getattr(alert, "text", "")
            )
            text = " ".join(str(raw_text or "").split())
            if text and text not in texts:
                texts.append(text)
        return texts

    @classmethod
    def _alert_summary_suffix(
        cls,
        alerts: list[AlertDescriptor] | list[dict] | None,
    ) -> str:
        """生成附在失败摘要后的页面错误/警告说明。"""
        texts = cls._error_warning_texts(alerts)
        if not texts:
            return ""
        joined = "；".join(texts[:3])
        if len(joined) > 300:
            joined = joined[:299] + "…"
        return f"；页面错误/警告：{joined}"

    @staticmethod
    def _snapshot_progress_key(snapshot: PageSnapshot) -> tuple:
        """生成用于无进展判定的页面状态键。

        :param snapshot: 当前观察快照。
        :return: 可比较的状态键元组。
        """
        element_state = [
            (
                element.role,
                element.tag,
                element.name,
                element.value,
                element.checked,
                element.is_visible,
                element.is_enabled,
            )
            for element in snapshot.elements
        ]
        element_digest = hashlib.sha1(
            json.dumps(element_state, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        return (
            snapshot.url,
            snapshot.title,
            snapshot.scroll_signature,
            tuple(sorted(alert.text for alert in snapshot.alerts)),
            snapshot.extracted_count,
            len(snapshot.elements),
            element_digest,
        )

    def _reset_invalid_scroll_state(self) -> None:
        """清零连续无效滚动计数与重复保护状态。"""
        self._invalid_scroll_key = None
        self._invalid_scroll_streak = 0
        self._invalid_scroll_direction = None
        self._invalid_scroll_same_direction_count = 0

    @staticmethod
    def _scroll_effective_direction(action: ScrollAction) -> str:
        """返回滚动动作的实际方向（to 优先于默认 direction）。"""
        if action.to == "top":
            return "up"
        if action.to == "bottom":
            return "down"
        return action.direction

    @staticmethod
    def _scroll_target_key(
        *,
        action: ScrollAction,
        target_element: ElementDescriptor | None,
    ) -> tuple:
        """返回无效滚动的目标/页面级键。"""
        if target_element is not None:
            return (
                "element",
                FlashRunner._target_identity(target_element),
            )
        if action.ref:
            return ("ref", action.ref)
        return ("page",)

    def _record_invalid_scroll(
        self,
        *,
        action: ScrollAction,
        target_element: ElementDescriptor | None,
    ) -> str:
        """记录一次无效滚动并返回分级提示文本。"""
        key = self._scroll_target_key(
            action=action,
            target_element=target_element,
        )
        direction = self._scroll_effective_direction(action)
        if key != self._invalid_scroll_key:
            self._invalid_scroll_key = key
            self._invalid_scroll_streak = 0
            self._invalid_scroll_direction = direction
            self._invalid_scroll_same_direction_count = 0
        if direction == self._invalid_scroll_direction:
            self._invalid_scroll_same_direction_count += 1
        else:
            self._invalid_scroll_direction = direction
            self._invalid_scroll_same_direction_count = 1
        self._invalid_scroll_streak += 1
        if self._invalid_scroll_streak >= (
            DEFAULT_INVALID_SCROLL_REPEAT_LIMIT
        ):
            return (
                "强提示：连续多次滚动未改变视图，继续滚动无效；"
                "请立即换一种方式（点击当前快照中列出的目标，点击会"
                "自动滚入视口，或用 read 查看内容），同方向重复滚动"
                "将按重复动作保护终止"
            )
        if self._invalid_scroll_streak >= DEFAULT_INVALID_SCROLL_HINT_LIMIT:
            return "滚动未改变视图，请换一种方式（点击可见目标或 read）"
        return ""

    @staticmethod
    def _action_key(
        *,
        action: Action,
        target_element: ElementDescriptor | None,
    ) -> tuple:
        """生成动作键，用于重复动作与无进展判定。

        目标元素的当前 ``value`` / ``checked`` 也纳入动作键，使滑块按键、
        勾选切换等目标状态推进的动作不会被误判为重复动作。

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
        target_state = (
            (target_element.value, target_element.checked)
            if target_element is not None
            else None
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
            data.get("dialog_action"),
            data.get("status"),
            data.get("method"),
            data.get("scope"),
            data.get("filename"),
            data.get("width"),
            data.get("height"),
            data.get("from_x"),
            data.get("from_y"),
            data.get("to_x"),
            data.get("to_y"),
            data.get("steps"),
            steps_key,
            data.get("option"),
            data.get("option_ref"),
            data.get("index"),
            data.get("exact"),
            data.get("by"),
            data.get("label"),
            target_state,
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
        for element in snapshot.hidden_elements:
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
            click_note = await self.driver.click(
                element,
                force=action.force,
                dialog_text=action.dialog_text,
                dialog_action=action.dialog_action,
            )
            return click_note or ""
        if isinstance(action, DownloadAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            record = await self.driver.download(
                element,
                filename=action.filename,
                timeout_ms=action.timeout_ms,
            )
            size_text = (
                f"{record.get('size')} 字节"
                if record.get("size") is not None
                else "大小未知"
            )
            return (
                f"下载完成：{record.get('filename')}"
                f"（{record.get('path')}，{size_text}，"
                f"耗时 {record.get('duration_ms')}ms）"
            )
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
        if isinstance(action, ChooseAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            option_element = (
                self._element_for(snapshot=snapshot, ref=action.option_ref)
                if action.option_ref
                else None
            )
            selected = await self.driver.choose(
                element,
                option=action.option,
                option_element=option_element,
                index=action.index,
                exact=action.exact,
                timeout_ms=action.timeout_ms,
            )
            if option_element is not None:
                self._last_targets = [option_element.model_dump()]
            return f"已选择：{selected or action.option or ''}"
        if isinstance(action, DateAction):
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            value = await self.driver.date(
                element,
                action.value,
                timeout_ms=action.timeout_ms,
            )
            return f"已设置日期：{value or action.value}"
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
        if isinstance(action, DragXYAction):
            await self.driver.drag_xy(
                from_x=action.from_x,
                from_y=action.from_y,
                to_x=action.to_x,
                to_y=action.to_y,
                steps=action.steps,
                duration_ms=action.duration_ms,
            )
            return (
                f"已完成坐标拖拽：({action.from_x:g}, {action.from_y:g})"
                f" → ({action.to_x:g}, {action.to_y:g})"
            )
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
                        dialog_action=step.dialog_action,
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
            self._last_scroll_result = await self.driver.scroll(
                action.direction,
                element=element,
                to=action.to,
                delta_x=action.delta_x,
                delta_y=action.delta_y,
            )
            return self._last_scroll_result.message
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
                status=action.status,
                method=action.method,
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
        if isinstance(action, ViewportAction):
            await self.driver.set_viewport(
                width=action.width,
                height=action.height,
            )
            return f"视口已设置为 {action.width}x{action.height}"
        if isinstance(action, StorageAction):
            value = await self.driver.storage(
                scope=action.scope,
                operation=action.operation,
                key=action.key,
                value=action.value,
            )
            storage_name = (
                "localStorage"
                if action.scope == "local"
                else "sessionStorage"
            )
            if action.operation == "get":
                return f"读取结果：{value}"
            if action.operation == "set":
                return f"已写入 {storage_name}[{action.key}]"
            if action.operation == "remove":
                return f"已移除 {storage_name}[{action.key}]"
            return f"已清空 {storage_name}"
        if isinstance(action, CookieAction):
            result = await self.driver.cookie(
                operation=action.operation,
                name=action.name,
                value=action.value,
                url=action.url,
                domain=action.domain,
                path=action.path,
            )
            if action.operation == "list":
                return f"cookie 列表：{result}"
            return result
        if isinstance(action, ClipboardAction):
            if action.operation == "read":
                value = await self.driver.clipboard(operation="read")
                return f"读取结果：{value}"
            await self.driver.clipboard(
                operation="write",
                text=action.text,
            )
            return f"已写入剪贴板：{action.text or ''}"
        if isinstance(action, KeyDownAction):
            await self.driver.key_down(action.key)
            return f"已按下按键 {action.key}"
        if isinstance(action, KeyUpAction):
            await self.driver.key_up(action.key)
            return f"已抬起按键 {action.key}"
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
                    raise await self._batch_step_error(
                        index=index,
                        total=len(action.steps),
                        step=step,
                        error=error,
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
                raise await self._batch_step_error(
                    index=index,
                    total=len(action.steps),
                    step=step,
                    error=error,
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

    async def _batch_step_error(
        self,
        *,
        index: int,
        total: int,
        step: Action,
        error: ActionError,
    ) -> ActionError:
        """包装批量子步骤失败，附带已完成前缀与页面现场信息。"""
        failure_scene = await self._save_failure_scene(error=error)
        note = self._failure_scene_note(failure_scene)
        completed = index - 1
        message = (
            f"批量操作第 {index} 步（共 {total} 步，{step.action}）失败"
            f"（已完成前 {completed} 步，不重放）：{error.message}{note}"
        )
        wrapped = ActionError(
            error_type=error.error_type,
            message=message,
            suggestions=error.suggestions,
        )
        if failure_scene:
            setattr(wrapped, "failure_scene", failure_scene)
        return wrapped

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
        if kind == "url_not_contains":
            expected = action.value or ""
            actual = self.driver.current_url
            passed = expected not in actual
            self._set_assertion(
                kind=kind,
                expected=expected,
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"URL 不应包含 {expected}：{actual}",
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
        if kind == "title_equals":
            expected = action.value or ""
            actual = await self.driver.page.title()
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
                    message=f"标题不等于 {expected}：{actual}",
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
        if kind in ("text_contains", "text_equals", "text_not_contains"):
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
            if kind == "text_contains":
                passed = expected in actual
            elif kind == "text_equals":
                passed = actual == expected
            else:
                passed = expected not in actual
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
        if kind == "value_contains":
            element = self._element_for(snapshot=snapshot, ref=action.ref)
            if element is None:
                raise ActionError(
                    error_type=ErrorType.STALE_REF,
                    message="值断言缺少目标元素",
                )
            expected = action.value or ""
            actual = await self.driver.read(kind="value", element=element)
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
                    message=(
                        f"值包含断言失败：期望包含 {expected}，实际 {actual}"
                    ),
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
        if kind == "attribute_contains":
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
                    message=(
                        f"属性包含断言失败：期望包含 {expected}，"
                        f"实际 {actual}"
                    ),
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
        if kind == "download_exists":
            target = (action.value or "").strip()
            downloads = self.driver.downloads
            if target:
                matched = [
                    item
                    for item in downloads
                    if self._download_matches(item, target)
                ]
            else:
                matched = downloads
            passed = bool(matched)
            actual = (
                "、".join(
                    str(item.get("filename") or "")
                    for item in downloads
                )
                or "无"
            )
            self._set_assertion(
                kind=kind,
                expected=target or "至少一次下载",
                actual=actual,
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"下载断言失败：未找到下载 {target or '记录'}，"
                        f"实际下载：{actual}"
                    ),
                )
            return
        if kind == "response_status":
            pattern = action.value or ""
            if not pattern:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="response_status 断言缺少 URL 匹配模式 value",
                )
            if action.expected is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="response_status 断言缺少 expected 状态码",
                )
            record = self.driver.find_latest_response(
                url_pattern=pattern
            )
            if record is None:
                self._set_assertion(
                    kind=kind,
                    expected=action.expected,
                    actual="无匹配响应",
                    passed=False,
                )
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"响应状态断言失败：未找到 URL 匹配 "
                        f"{pattern} 的响应"
                    ),
                )
            actual_status = record.get("status")
            passed = actual_status == action.expected
            self._set_assertion(
                kind=kind,
                expected=action.expected,
                actual=(
                    f"{actual_status}（{record.get('url')} "
                    f"{record.get('method')}）"
                ),
                passed=passed,
            )
            if not passed:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=(
                        f"响应状态断言失败：{record.get('url')} "
                        f"状态码 {actual_status}，期望 {action.expected}"
                    ),
                )
            return
        if kind == "dialog_message_contains":
            expected = action.value or ""
            events = self.driver.dialog_events
            if not events:
                self._set_assertion(
                    kind=kind,
                    expected=expected,
                    actual="无原生对话框",
                    passed=False,
                )
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="原生对话框断言失败：尚无对话框记录",
                )
            latest = events[-1]
            actual = str(latest.get("message") or "")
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
                    message=(
                        f"原生对话框消息不包含 {expected}：{actual}"
                    ),
                )
            return
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知断言类型：{kind}",
        )

    @staticmethod
    def _download_matches(item: dict, target: str) -> bool:
        """按文件名、完整路径或路径 basename 匹配下载记录。"""
        filename = str(item.get("filename") or "")
        path_text = str(item.get("path") or "")
        if not target:
            return True
        if target in {filename, path_text}:
            return True
        if path_text and Path(path_text).name == target:
            return True
        try:
            if Path(target).expanduser().resolve() == Path(path_text):
                return True
        except OSError:
            pass
        # 也允许用文件名片段或相对路径片段匹配
        return target in filename or target in path_text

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
        frames_text = await self._collect_frame_evidence(snapshot)
        last_error: Exception | None = None
        # 校验调用异常（超时、网络/连接错误等）自动重试一次相同校验。
        for attempt in range(2):
            try:
                return await self.finish_checker.check(
                    goal=goal,
                    summary=action.summary,
                    steps=self.transcript.steps,
                    url=snapshot.url,
                    title=snapshot.title,
                    page_text=page_text,
                    frames_text=frames_text,
                    total_steps=len(self.transcript.steps),
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:  # noqa: BLE001
                last_error = error
                if attempt == 0:
                    logger.warning(
                        "完成校验调用异常，重试一次：{}",
                        error,
                    )
        return FinishVerdict(
            completed=False,
            reason=f"完成校验调用失败：{last_error}",
            is_infrastructure_error=True,
        )

    async def _collect_frame_evidence(
        self,
        snapshot: PageSnapshot,
    ) -> str:
        """收集 iframe 元数据摘要与各子 frame 的文本/表格读取结果。"""
        frames: list[FrameDescriptor] = list(snapshot.frames)
        if not frames:
            collect = getattr(self.driver, "collect_frames", None)
            if callable(collect):
                try:
                    frames = await collect()
                except Exception as error:  # noqa: BLE001
                    logger.debug("完成校验收集 frame 元数据失败：{}", error)
                    frames = []
        if not frames:
            return ""
        parts: list[str] = []
        frames_summary = format_frames(frames)
        if frames_summary:
            parts.append(frames_summary)
        read = getattr(self.driver, "read", None)
        if callable(read):
            for frame in frames:
                if (
                    frame.frame_index == 0
                    and frame.parent_frame_index is None
                ):
                    continue
                try:
                    frame_text = await read(
                        kind="text",
                        frame_index=frame.frame_index,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug(
                        "完成校验读取 frame 文本失败：frame_index={}, {}",
                        frame.frame_index,
                        error,
                    )
                    frame_text = ""
                if str(frame_text or "").strip():
                    parts.append(
                        f"frame {frame.frame_index} 文本：\n"
                        f"{str(frame_text)[:3000]}"
                    )
                try:
                    frame_table = await read(
                        kind="table",
                        frame_index=frame.frame_index,
                    )
                except Exception as error:  # noqa: BLE001
                    logger.debug(
                        "完成校验读取 frame 表格失败：frame_index={}, {}",
                        frame.frame_index,
                        error,
                    )
                    frame_table = ""
                if str(frame_table or "").strip():
                    parts.append(
                        f"frame {frame.frame_index} 表格：\n"
                        f"{str(frame_table)[:3000]}"
                    )
        return "\n\n".join(parts)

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
            "extraction_warning": snapshot.extraction_warning,
            "frames": [
                frame.model_dump() for frame in snapshot.frames
            ],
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
            "viewport": {
                "width": snapshot.width,
                "height": snapshot.height,
            },
        }

    def _result(
        self,
        *,
        status: TaskStatus,
        summary: str,
        steps: int,
        error: str | None,
        failure_scene: dict[str, Any] | None = None,
    ) -> RunResult:
        finished_at = time.time()
        usage = getattr(self.llm, "usage", {}) or {}
        duration_ms = (
            int((finished_at - self._started_at) * 1000)
            if self._started_at
            else 0
        )
        parse_stats = self._parse_failure_stats_snapshot()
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
            failure_scene=failure_scene,
            last_raw_output=(
                self._last_raw_output if parse_stats else ""
            ),
            parse_failure_stats=parse_stats,
        )
