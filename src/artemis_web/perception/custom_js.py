"""自定义 JS 元素提取器。

开启后固定读取 filters/custom_extractor.js：
- 按 frame 遍历 ``page.frames``，每个 frame 分别执行 JS 并标记 ``frame_index``
- JS 先执行，返回要保留的元素数组
- 真实页面返回空数组时在超时预算内轮询重试，仍为空才失败
- ``about:`` 初始页返回空数组视为正常
- 导航/刷新导致上下文销毁时做有限时间/次数重试
- 返回结构非法或 JS 异常直接失败（跨域/子 frame 失败只跳过该 frame）
- 单个元素定位不唯一或不可见时丢弃并记录日志，不终止任务
- 内置逻辑只负责补全 locator、role/name/bbox 等字段
"""

import asyncio
import hashlib
import time
from pathlib import Path
from typing import Any

from playwright.async_api import Frame, Page

from artemis_web.config.constants import (
    DEFAULT_CUSTOM_JS_CONTEXT_RETRY_INTERVAL_MS,
    DEFAULT_CUSTOM_JS_CONTEXT_RETRY_TIMES,
    DEFAULT_CUSTOM_JS_CONTEXT_RETRY_TIMEOUT_SECONDS,
    DEFAULT_CUSTOM_JS_EMPTY_RETRY_INTERVAL_MS,
    DEFAULT_CUSTOM_JS_EMPTY_RETRY_TIMES,
    DEFAULT_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS,
    DEFAULT_CUSTOM_JS_LOADING_MASK_WAIT_MS,
    DEFAULT_CUSTOM_JS_TIMEOUT_SECONDS,
    DEFAULT_MAX_FRAME_DEPTH,
    DEFAULT_MAX_FRAMES,
    DEFAULT_PAGE_READY_TIMEOUT_MS,
    DEFAULT_SETTLE_INTERVAL_MS,
    DEFAULT_SETTLE_TIMEOUT_MS,
)
from artemis_web.drivers.types import BBox, ElementDescriptor
from artemis_web.perception.stability import wait_for_dom_stable
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_CONTEXT_DESTROYED_MARKERS = (
    "execution context was destroyed",
    "cannot find context",
    "inspected target navigated",
    "target closed",
    "frame was detached",
    "frame got detached",
    "execution context is not available",
    "most likely because of a navigation",
)

_LOADING_MASK_JS = """
() => {
  const vw = window.innerWidth || 0;
  const vh = window.innerHeight || 0;
  if (!vw || !vh) return false;
  const selectors = [
    '[class*="loading"]',
    '[class*="loader"]',
    '[class*="spinner"]',
    '[class*="mask"]',
    '[class*="overlay"]',
    '[aria-busy="true"]',
  ].join(',');
  let nodes = [];
  try {
    nodes = Array.from(document.querySelectorAll(selectors));
  } catch (error) {
    return false;
  }
  return nodes.some((el) => {
    if (!el || el.nodeType !== 1) return false;
    const rect = el.getBoundingClientRect();
    if (rect.width < vw * 0.7 || rect.height < vh * 0.7) return false;
    const style = window.getComputedStyle(el);
    return (
      style.display !== 'none' &&
      style.visibility !== 'hidden' &&
      parseFloat(style.opacity || '1') !== 0 &&
      (style.position === 'fixed' || style.position === 'absolute')
    );
  });
}
"""


class CustomJsError(Exception):
    """自定义 JS 返回不合法时抛出的异常。"""

    def __init__(self, *, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class CustomJsConfigError(ValueError):
    """自定义 JS 配置文件错误。"""


class CustomJsExtractor:
    """执行固定 JS 并按返回结果补全元素描述符。"""

    def __init__(
        self,
        *,
        js_source: str,
        timeout_seconds: float = DEFAULT_CUSTOM_JS_TIMEOUT_SECONDS,
        empty_retry_times: int | None = None,
        empty_retry_interval_ms: int = (
            DEFAULT_CUSTOM_JS_EMPTY_RETRY_INTERVAL_MS
        ),
        empty_timeout_seconds: float | None = None,
        ready_timeout_ms: int = DEFAULT_PAGE_READY_TIMEOUT_MS,
        context_retry_times: int = DEFAULT_CUSTOM_JS_CONTEXT_RETRY_TIMES,
        context_retry_interval_ms: int = (
            DEFAULT_CUSTOM_JS_CONTEXT_RETRY_INTERVAL_MS
        ),
        context_retry_timeout_seconds: float = (
            DEFAULT_CUSTOM_JS_CONTEXT_RETRY_TIMEOUT_SECONDS
        ),
        max_frames: int = DEFAULT_MAX_FRAMES,
        max_frame_depth: int = DEFAULT_MAX_FRAME_DEPTH,
    ) -> None:
        """初始化提取器。

        ``empty_timeout_seconds`` 指定空结果轮询的总超时预算（默认启用
        超时模式）。仅当调用方显式传入 ``empty_retry_times`` 且未指定
        ``empty_timeout_seconds`` 时，保留旧版固定重试次数模式以兼容
        既有调用方。

        :param js_source: 自定义 JS 源码。
        :param timeout_seconds: 单次 JS 执行超时（秒）。
        :param empty_retry_times: 旧版固定重试次数（兼容参数）。
        :param empty_retry_interval_ms: 空结果轮询间隔（毫秒）。
        :param empty_timeout_seconds: 空结果轮询总超时（秒）。
        :param ready_timeout_ms: 等待页面 readyState 的超时（毫秒）。
        :param context_retry_times: 上下文销毁重试次数。
        :param context_retry_interval_ms: 上下文销毁重试间隔（毫秒）。
        :param context_retry_timeout_seconds: 上下文销毁重试总预算（秒）。
        :param max_frames: 最多处理的 frame 数量。
        :param max_frame_depth: 最多处理的 frame 嵌套深度。
        """
        self._js_source = js_source
        self._enrich_js = (
            Path(__file__)
            .with_name("custom_js_enrich_js.js")
            .read_text(encoding="utf-8")
        )
        self._timeout_seconds = timeout_seconds
        if empty_timeout_seconds is None and empty_retry_times is not None:
            # 旧版调用方只传 empty_retry_times：沿用固定次数重试。
            self._empty_timeout_seconds: float | None = None
            self._empty_retry_times = max(0, empty_retry_times)
        else:
            timeout_value = (
                DEFAULT_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS
                if empty_timeout_seconds is None
                else empty_timeout_seconds
            )
            self._empty_timeout_seconds = max(0.0, float(timeout_value))
            self._empty_retry_times = max(
                0,
                (
                    empty_retry_times
                    if empty_retry_times is not None
                    else DEFAULT_CUSTOM_JS_EMPTY_RETRY_TIMES
                ),
            )
        self._empty_retry_interval_ms = max(1, empty_retry_interval_ms)
        self._ready_timeout_ms = ready_timeout_ms
        self._context_retry_times = max(0, context_retry_times)
        self._context_retry_interval_ms = max(
            1,
            context_retry_interval_ms,
        )
        self._context_retry_timeout_seconds = max(
            0.0,
            float(context_retry_timeout_seconds),
        )
        self._max_frames = max(1, max_frames)
        self._max_frame_depth = max(0, max_frame_depth)
        self.sha256 = hashlib.sha256(
            js_source.encode("utf-8")
        ).hexdigest()

    async def extract(
        self,
        page: Page,
        *,
        deadline: float | None = None,
    ) -> list[ElementDescriptor]:
        """按 frame 执行自定义 JS 并返回补全后的元素列表。

        :param page: Playwright 页面对象。
        :param deadline: 可选的单步截止时间（``time.monotonic()``）。
        :return: 元素描述符列表（ref 尚未分配）。
        :raises CustomJsError: 返回值不合法或元素不可用时。
        """
        self._ensure_page_open(page)
        raw_result = await self._extract_raw(
            page=page,
            deadline=deadline,
        )
        if not raw_result:
            # 任务初始页是 about:blank，此时没有元素是正常状态，
            # 应让模型先执行 navigate。
            if self._is_blank_page(page):
                return []
            raw_result, attempts, waited_seconds = (
                await self._retry_empty(
                    page,
                    deadline=deadline,
                )
            )
            if not isinstance(raw_result, list):
                raise CustomJsError(
                    code="return_not_array",
                    detail=f"实际类型：{type(raw_result).__name__}",
                )
            if not raw_result:
                raise CustomJsError(
                    code="empty_result",
                    detail=self._empty_result_detail(
                        page=page,
                        attempts=attempts,
                        waited_seconds=waited_seconds,
                    ),
                )

        enriched = await self._enrich(
            page=page,
            items=raw_result,
            deadline=deadline,
        )

        elements: list[ElementDescriptor] = []
        for index, item in enumerate(raw_result):
            data = enriched.get(index)
            if not data or not data.get("found"):
                logger.warning(
                    "自定义 JS 元素定位失败，已跳过：index={}, xpath={}",
                    index,
                    item.get("xpath") or item.get("selector"),
                )
                continue
            if data.get("count") != 1:
                logger.warning(
                    "自定义 JS 元素定位不唯一，已跳过："
                    "index={}, count={}, xpath={}",
                    index,
                    data.get("count"),
                    item.get("xpath") or item.get("selector"),
                )
                continue
            if not data.get("visible"):
                # 广告/浮层动画期间元素会瞬时不可见，不能因此终止整个任务。
                logger.warning(
                    "自定义 JS 元素不可见，已跳过：index={}, xpath={}",
                    index,
                    item.get("xpath") or item.get("selector"),
                )
                continue
            elements.append(
                self._describe(item=item, data=data, index=index)
            )
        return elements

    @staticmethod
    def _ensure_page_open(page: Page) -> None:
        """页面已关闭时立即按执行失败处理，避免空结果轮询。"""
        try:
            is_closed = page.is_closed()
        except Exception:  # noqa: BLE001
            is_closed = False
        if is_closed:
            raise CustomJsError(
                code="execution_failed",
                detail="Target closed",
            )

    def _select_frames(self, page: Page) -> list[tuple[int, Frame]]:
        """按 page.frames 顺序选出受数量和深度限制的 frame。"""
        selected: list[tuple[int, Frame]] = []
        for frame_index, frame in enumerate(page.frames):
            if len(selected) >= self._max_frames:
                break
            depth = self._frame_depth(frame)
            if depth > self._max_frame_depth:
                logger.debug(
                    "frame 嵌套过深，已跳过：frame_index={}, depth={}",
                    frame_index,
                    depth,
                )
                continue
            selected.append((frame_index, frame))
        return selected

    @staticmethod
    def _frame_depth(frame: Frame) -> int:
        """计算 frame 相对主页面的嵌套深度。"""
        depth = 0
        current = frame
        while getattr(current, "parent_frame", None) is not None:
            depth += 1
            current = current.parent_frame
            if depth > 32:
                break
        return depth

    async def _extract_raw(
        self,
        *,
        page: Page,
        deadline: float | None,
    ) -> list[dict]:
        """遍历所有选中 frame 执行 JS，收集带 frame_index 的原始元素。"""
        self._ensure_page_open(page)
        try:
            frames = self._select_frames(page)
        except Exception as error:  # noqa: BLE001
            raise CustomJsError(
                code="execution_failed",
                detail=str(error),
            ) from error
        collected: list[dict] = []
        for frame_index, frame in frames:
            try:
                raw_result = await self._evaluate_on_frame(
                    page=page,
                    frame_index=frame_index,
                    frame=frame,
                    script=self._js_source,
                    timeout_seconds=self._timeout_seconds,
                    deadline=deadline,
                )
            except CustomJsError as error:
                if frame_index == 0:
                    raise
                logger.warning(
                    "子 frame 自定义 JS 执行失败，已跳过："
                    "frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            if not isinstance(raw_result, list):
                if frame_index == 0:
                    raise CustomJsError(
                        code="return_not_array",
                        detail=f"实际类型：{type(raw_result).__name__}",
                    )
                logger.warning(
                    "子 frame 自定义 JS 返回非数组，已跳过："
                    "frame_index={}, type={}",
                    frame_index,
                    type(raw_result).__name__,
                )
                continue
            for item in raw_result:
                if not isinstance(item, dict):
                    if frame_index == 0:
                        raise CustomJsError(
                            code="invalid_element",
                            detail=(
                                "下标 "
                                f"{len(collected)} 不是对象"
                            ),
                        )
                    logger.warning(
                        "子 frame 元素不是对象，已跳过：frame_index={}",
                        frame_index,
                    )
                    continue
                collected.append(
                    {**item, "frame_index": frame_index}
                )
        return collected

    async def _enrich(
        self,
        *,
        page: Page,
        items: list[Any],
        deadline: float | None = None,
    ) -> dict[int, dict]:
        """按 frame 批量补全元素字段，避免逐元素 Playwright 往返。

        :param page: Playwright 页面对象。
        :param items: 自定义 JS 返回的原始元素数组。
        :param deadline: 可选的单步截止时间。
        :return: 下标 → 补全结果。
        """
        try:
            frames = page.frames
        except Exception as error:  # noqa: BLE001
            raise CustomJsError(
                code="execution_failed",
                detail=str(error),
            ) from error
        grouped: dict[int, list[tuple[int, dict]]] = {}
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise CustomJsError(
                    code="invalid_element",
                    detail=f"下标 {index} 不是对象",
                )
            if not (
                item.get("xpath")
                or item.get("selector")
                or item.get("css_path")
            ):
                raise CustomJsError(
                    code="invalid_element",
                    detail=(
                        f"下标 {index} 缺少 xpath/selector/css_path"
                    ),
                )
            frame_index = int(item.get("frame_index", 0) or 0)
            grouped.setdefault(frame_index, []).append((index, item))

        enriched: dict[int, dict] = {}
        for frame_index, group in grouped.items():
            frame = (
                frames[frame_index]
                if 0 <= frame_index < len(frames)
                else page.main_frame
            )
            payload = [item for _, item in group]
            try:
                results = await self._evaluate_on_frame(
                    page=page,
                    frame_index=frame_index,
                    frame=frame,
                    script=self._enrich_js,
                    arg=payload,
                    timeout_seconds=self._timeout_seconds,
                    deadline=deadline,
                )
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "自定义 JS 批量补全失败，跳过该 frame："
                    "frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            if not isinstance(results, list):
                continue
            for (index, _), data in zip(group, results):
                if isinstance(data, dict):
                    enriched[index] = data
        return enriched

    async def _evaluate_on_frame(
        self,
        *,
        page: Page,
        frame_index: int,
        frame: Frame,
        script: str,
        arg: Any = None,
        timeout_seconds: float | None = None,
        deadline: float | None = None,
    ) -> Any:
        """在指定 frame 执行 JS，并对上下文销毁错误做有限重试。"""
        timeout = (
            self._timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        context_started = time.monotonic()
        context_deadline = (
            context_started + self._context_retry_timeout_seconds
        )
        if deadline is not None:
            context_deadline = min(context_deadline, deadline)
        attempt = 0
        last_error: Exception | None = None
        while True:
            current_frame = self._resolve_frame(
                page=page,
                frame_index=frame_index,
                fallback=frame,
            )
            remaining_deadline = (
                deadline if deadline is not None else None
            )
            budget = timeout
            if remaining_deadline is not None:
                budget = min(
                    budget,
                    max(0.001, remaining_deadline - time.monotonic()),
                )
            try:
                if arg is None:
                    return await asyncio.wait_for(
                        current_frame.evaluate(script),
                        timeout=budget,
                    )
                return await asyncio.wait_for(
                    current_frame.evaluate(script, arg),
                    timeout=budget,
                )
            except asyncio.TimeoutError as error:
                raise CustomJsError(
                    code="execution_failed",
                    detail=f"执行超过 {timeout}s",
                ) from error
            except CustomJsError:
                raise
            except Exception as error:  # noqa: BLE001
                last_error = error
                if not self._is_context_destroyed(error):
                    raise CustomJsError(
                        code="execution_failed",
                        detail=str(error),
                    ) from error
                attempt += 1
                remaining = context_deadline - time.monotonic()
                if (
                    attempt > self._context_retry_times
                    or remaining <= 0
                ):
                    code = (
                        "execution_failed"
                        if self._is_target_closed(error)
                        else "context_destroyed"
                    )
                    raise CustomJsError(
                        code=code,
                        detail=(
                            f"重试 {attempt - 1} 次后仍失败：{error}"
                        ),
                    ) from error
                await self._wait_before_context_retry(
                    page=page,
                    remaining_seconds=remaining,
                )
        # pragma: no cover - 循环只会 return 或 raise
        raise CustomJsError(
            code="execution_failed",
            detail=str(last_error),
        )

    @staticmethod
    def _resolve_frame(
        *,
        page: Page,
        frame_index: int,
        fallback: Frame,
    ) -> Frame:
        """重试时重新按 frame_index 获取最新 frame 对象。"""
        try:
            frames = page.frames
            if 0 <= frame_index < len(frames):
                return frames[frame_index]
        except Exception:  # noqa: BLE001
            pass
        return fallback

    async def _wait_before_context_retry(
        self,
        *,
        page: Page,
        remaining_seconds: float,
    ) -> None:
        """上下文销毁后等待页面 ready 与 DOM 稳定再重试。"""
        wait_ms = min(
            self._ready_timeout_ms,
            max(1, int(remaining_seconds * 1000)),
        )
        await self._wait_until_ready(page, timeout_ms=wait_ms)
        remaining = remaining_seconds - wait_ms / 1000
        if remaining <= 0:
            return
        try:
            await wait_for_dom_stable(
                page,
                timeout_ms=min(
                    DEFAULT_SETTLE_TIMEOUT_MS,
                    max(1, int(remaining * 1000)),
                ),
                interval_ms=DEFAULT_SETTLE_INTERVAL_MS,
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待 DOM 稳定失败，继续重试：{}", error)
        remaining = remaining_seconds - (
            wait_ms / 1000
        ) - DEFAULT_SETTLE_INTERVAL_MS / 1000
        if remaining > 0:
            await asyncio.sleep(
                min(
                    self._context_retry_interval_ms / 1000,
                    remaining,
                )
            )

    @staticmethod
    def _is_context_destroyed(error: Exception) -> bool:
        """判断异常是否属于导航/刷新导致的上下文销毁。"""
        message = str(error).lower()
        return any(
            marker in message
            for marker in _CONTEXT_DESTROYED_MARKERS
        )

    @staticmethod
    def _is_target_closed(error: Exception) -> bool:
        """判断异常是否为页面/浏览器已关闭。"""
        message = str(error).lower()
        return "target closed" in message or "page closed" in message

    async def _evaluate(
        self,
        page: Page,
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        """执行自定义 JS（兼容旧调用方），异常转为 CustomJsError。"""
        return await self._evaluate_on_frame(
            page=page,
            frame_index=0,
            frame=page.main_frame,
            script=self._js_source,
            timeout_seconds=timeout_seconds,
        )

    async def _retry_empty(
        self,
        page: Page,
        *,
        deadline: float | None = None,
    ) -> tuple[Any, int, float]:
        """页面瞬时为空时等待就绪并重试执行。

        :param page: Playwright 页面对象。
        :param deadline: 可选的单步截止时间。
        :return: (最后一次执行结果, 重试次数, 已等待秒数)。
        """
        if self._empty_timeout_seconds is None:
            return await self._retry_empty_by_count(
                page,
                deadline=deadline,
            )
        return await self._retry_empty_by_timeout(
            page,
            deadline=deadline,
        )

    async def _retry_empty_by_timeout(
        self,
        page: Page,
        *,
        deadline: float | None = None,
    ) -> tuple[Any, int, float]:
        """在超时预算内按固定间隔轮询，直到返回非空数组。"""
        assert self._empty_timeout_seconds is not None
        started = time.monotonic()
        empty_deadline = started + self._empty_timeout_seconds
        if deadline is not None:
            empty_deadline = min(empty_deadline, deadline)
        attempts = 0
        last_result: Any = []
        while True:
            remaining = empty_deadline - time.monotonic()
            if remaining <= 0:
                break
            await self._wait_until_ready(
                page,
                timeout_ms=min(
                    self._ready_timeout_ms,
                    max(1, int(remaining * 1000)),
                ),
            )
            remaining = empty_deadline - time.monotonic()
            if remaining <= 0:
                break
            await self._wait_for_loading_mask_gone(
                page,
                timeout_ms=min(
                    DEFAULT_CUSTOM_JS_LOADING_MASK_WAIT_MS,
                    max(1, int(remaining * 1000)),
                ),
            )
            remaining = empty_deadline - time.monotonic()
            if attempts > 0 and remaining > 0:
                await asyncio.sleep(
                    min(self._empty_retry_interval_ms / 1000, remaining)
                )
            remaining = empty_deadline - time.monotonic()
            if remaining <= 0:
                break
            attempts += 1
            try:
                raw_result = await self._extract_raw(
                    page=page,
                    deadline=min(
                        empty_deadline,
                        time.monotonic() + self._timeout_seconds,
                    ),
                )
            except CustomJsError as error:
                if error.code == "execution_failed" and (
                    "执行超过" in error.detail
                ):
                    if remaining <= self._timeout_seconds:
                        break
                raise
            last_result = raw_result
            if raw_result:
                return (
                    raw_result,
                    attempts,
                    time.monotonic() - started,
                )
            logger.debug(
                "自定义 JS 返回空数组，已等待 {:.1f}s/{}s，"
                "重试 {} 次：url={}",
                time.monotonic() - started,
                self._empty_timeout_seconds,
                attempts,
                self._safe_url(page),
            )
        return last_result, attempts, time.monotonic() - started

    async def _retry_empty_by_count(
        self,
        page: Page,
        *,
        deadline: float | None = None,
    ) -> tuple[Any, int, float]:
        """旧版固定次数重试模式，保持既有调用方行为。"""
        started = time.monotonic()
        raw_result: Any = []
        attempts = 0
        for attempt in range(self._empty_retry_times):
            if deadline is not None and time.monotonic() >= deadline:
                break
            await self._wait_until_ready(page)
            await asyncio.sleep(self._empty_retry_interval_ms / 1000)
            attempts = attempt + 1
            raw_result = await self._extract_raw(
                page=page,
                deadline=deadline,
            )
            if raw_result:
                return (
                    raw_result,
                    attempts,
                    time.monotonic() - started,
                )
            logger.debug(
                "自定义 JS 返回空数组，重试 {}/{}：url={}",
                attempt + 1,
                self._empty_retry_times,
                self._safe_url(page),
            )
        return raw_result, attempts, time.monotonic() - started

    async def _wait_for_loading_mask_gone(
        self,
        page: Page,
        *,
        timeout_ms: int,
    ) -> None:
        """全屏 loader/遮罩存在时在预算内等待其消失。"""
        try:
            await page.wait_for_function(
                f"() => !({_LOADING_MASK_JS.strip()})()",
                timeout=max(1, timeout_ms),
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待全屏加载遮罩消失超时，继续重试：{}", error)

    async def _wait_until_ready(
        self,
        page: Page,
        *,
        timeout_ms: int | None = None,
    ) -> None:
        """等待页面离开 loading 状态，超时后继续重试。"""
        try:
            await page.wait_for_function(
                "document.readyState !== 'loading'",
                timeout=(
                    self._ready_timeout_ms
                    if timeout_ms is None
                    else timeout_ms
                ),
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待页面就绪超时，继续重试：{}", error)

    def _empty_result_detail(
        self,
        *,
        page: Page,
        attempts: int,
        waited_seconds: float,
    ) -> str:
        """构造便于排查空结果的错误详情。"""
        url = self._safe_url(page)
        if self._empty_timeout_seconds is not None:
            timing = (
                f"超时 {self._empty_timeout_seconds:.1f}s，"
                f"实际等待 {waited_seconds:.1f}s，重试 {attempts} 次"
            )
        else:
            timing = (
                f"固定重试 {attempts} 次，"
                f"实际等待 {waited_seconds:.1f}s"
            )
        return (
            f"自定义 JS 返回空数组，{timing}，url={url or '未知'}"
        )

    @staticmethod
    def _safe_url(page: Page) -> str:
        """安全读取当前 URL，页面关闭时返回空串。"""
        try:
            return str(page.url or "")
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    def _is_blank_page(page: Page) -> bool:
        """判断是否为 ``about:`` 初始页。"""
        try:
            url = str(page.url or "")
        except Exception:  # noqa: BLE001
            return False
        return url == "about:blank" or url.startswith("about:")

    @staticmethod
    def _describe(
        *,
        item: dict,
        data: dict,
        index: int,
    ) -> ElementDescriptor:
        """合并自定义 JS 返回项与批量补全结果。"""
        tag = str(item.get("tag") or data.get("tag") or "")
        role = str(item.get("role") or data.get("role") or "")
        is_form_control = tag.lower() in {"input", "select", "textarea"}
        name = str(item.get("name") or "").strip()
        if not name:
            name = str(data.get("aria_label") or "").strip()
        if not name:
            name = str(
                item.get("label")
                or data.get("label")
                or ""
            ).strip()
        if not name and is_form_control:
            name = str(
                item.get("placeholder")
                or data.get("placeholder")
                or ""
            ).strip()
            if not name:
                name = str(data.get("title") or "").strip()
            if not name:
                name = str(data.get("name_attr") or "").strip()
            if not name:
                name = str(data.get("id_attr") or "").strip()
        if not name and not is_form_control:
            name = str(data.get("text") or "").strip()
            if not name:
                name = str(
                    item.get("placeholder")
                    or data.get("placeholder")
                    or ""
                ).strip()
            if not name:
                name = str(data.get("title") or "").strip()
            if not name:
                name = str(data.get("alt") or "").strip()
            if not name:
                name = str(data.get("name_attr") or "").strip()
            if not name:
                name = str(data.get("id_attr") or "").strip()

        text = str(item.get("text") or data.get("text") or "").strip()
        value = str(item.get("value") or data.get("value") or "")
        checked = (
            bool(item["checked"])
            if "checked" in item
            else bool(data.get("checked", False))
        )
        is_enabled = (
            bool(item["is_enabled"])
            if "is_enabled" in item
            else bool(data.get("enabled", True))
        )
        bbox = CustomJsExtractor._parse_bbox(
            item.get("bbox")
        ) or CustomJsExtractor._parse_bbox(data.get("bbox"))
        class_name = (
            ""
            if name
            else str(
                item.get("class_name")
                or data.get("class_name")
                or ""
            )
        )

        return ElementDescriptor(
            ref="",
            source_ref=f"c{index + 1}",
            role=role,
            name=name[:60],
            tag=tag,
            type=str(item.get("type") or data.get("type") or ""),
            label=str(
                item.get("label") or data.get("label") or ""
            ),
            placeholder=str(
                item.get("placeholder")
                or data.get("placeholder")
                or ""
            ),
            text=text[:60],
            test_id=str(
                item.get("test_id") or data.get("test_id") or ""
            ),
            href=str(item.get("href") or data.get("href") or ""),
            value=value,
            checked=checked,
            is_enabled=is_enabled,
            is_visible=True,
            frame_index=int(item.get("frame_index", 0) or 0),
            css_path=str(
                item.get("css_path")
                or item.get("selector")
                or ""
            ),
            xpath=str(item.get("xpath") or ""),
            bbox=bbox,
            container=str(item.get("container") or ""),
            class_name=class_name[:60],
        )

    @staticmethod
    def _parse_bbox(raw: Any) -> BBox | None:
        if not isinstance(raw, dict):
            return None
        try:
            return BBox(
                x=float(raw["x"]),
                y=float(raw["y"]),
                width=float(raw["width"]),
                height=float(raw["height"]),
            )
        except (KeyError, TypeError, ValueError):
            return None
