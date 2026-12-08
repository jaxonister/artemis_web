"""自定义 JS 元素提取器。

开启后固定读取 filters/custom_extractor.js：
- JS 先执行，返回要保留的元素数组
- 真实页面返回空数组时先等待页面就绪并重试，仍为空才失败
- ``about:`` 初始页返回空数组视为正常
- 返回结构非法或 JS 异常直接失败
- 单个元素定位不唯一或不可见时丢弃并记录日志，不终止任务
- 内置逻辑只负责补全 locator、role/name/bbox 等字段
"""

import asyncio
import hashlib
from typing import Any

from playwright.async_api import Locator, Page

from artemis_web.config.constants import (
    DEFAULT_CUSTOM_JS_EMPTY_RETRY_INTERVAL_MS,
    DEFAULT_CUSTOM_JS_EMPTY_RETRY_TIMES,
    DEFAULT_CUSTOM_JS_TIMEOUT_SECONDS,
    DEFAULT_PAGE_READY_TIMEOUT_MS,
)
from artemis_web.drivers.types import BBox, ElementDescriptor
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)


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
        empty_retry_times: int = DEFAULT_CUSTOM_JS_EMPTY_RETRY_TIMES,
        empty_retry_interval_ms: int = (
            DEFAULT_CUSTOM_JS_EMPTY_RETRY_INTERVAL_MS
        ),
        ready_timeout_ms: int = DEFAULT_PAGE_READY_TIMEOUT_MS,
    ) -> None:
        self._js_source = js_source
        self._timeout_seconds = timeout_seconds
        self._empty_retry_times = max(0, empty_retry_times)
        self._empty_retry_interval_ms = max(0, empty_retry_interval_ms)
        self._ready_timeout_ms = ready_timeout_ms
        self.sha256 = hashlib.sha256(
            js_source.encode("utf-8")
        ).hexdigest()

    async def extract(self, page: Page) -> list[ElementDescriptor]:
        """执行自定义 JS 并返回补全后的元素列表。

        :param page: Playwright 页面对象。
        :return: 元素描述符列表（ref 尚未分配）。
        :raises CustomJsError: 返回值不合法或元素不可用时。
        """
        raw_result: Any = await self._evaluate(page)
        if not isinstance(raw_result, list):
            raise CustomJsError(
                code="return_not_array",
                detail=f"实际类型：{type(raw_result).__name__}",
            )
        if not raw_result:
            # 任务初始页是 about:blank，此时没有元素是正常状态，
            # 应让模型先执行 navigate。
            if self._is_blank_page(page):
                return []
            # 重定向/SPA 渲染期间页面可能瞬时为空，先等待就绪并重试；
            # 重试后仍为空才视为真实失败。
            raw_result = await self._retry_empty(page)
            if not isinstance(raw_result, list):
                raise CustomJsError(
                    code="return_not_array",
                    detail=f"实际类型：{type(raw_result).__name__}",
                )
            if not raw_result:
                raise CustomJsError(
                    code="empty_result",
                    detail="自定义 JS 返回空数组",
                )

        elements: list[ElementDescriptor] = []
        for index, item in enumerate(raw_result):
            if not isinstance(item, dict):
                raise CustomJsError(
                    code="invalid_element",
                    detail=f"下标 {index} 不是对象",
                )
            locator = self._locator_for(page=page, item=item)
            if locator is None:
                raise CustomJsError(
                    code="invalid_element",
                    detail=(
                        f"下标 {index} 缺少 xpath/selector/css_path"
                    ),
                )
            try:
                count = await locator.count()
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "自定义 JS 元素定位失败，已跳过：index={}, error={}",
                    index,
                    error,
                )
                continue
            if count != 1:
                logger.warning(
                    "自定义 JS 元素定位不唯一，已跳过："
                    "index={}, count={}, xpath={}",
                    index,
                    count,
                    item.get("xpath") or item.get("selector"),
                )
                continue
            try:
                is_visible = await locator.is_visible()
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "自定义 JS 元素可见性检查失败，已跳过："
                    "index={}, error={}",
                    index,
                    error,
                )
                continue
            if not is_visible:
                # 广告/浮层动画期间元素会瞬时不可见，不能因此终止整个任务。
                logger.warning(
                    "自定义 JS 元素不可见，已跳过：index={}, xpath={}",
                    index,
                    item.get("xpath") or item.get("selector"),
                )
                continue
            elements.append(
                await self._describe(
                    locator=locator,
                    item=item,
                    index=index,
                )
            )
        return elements

    async def _evaluate(self, page: Page) -> Any:
        """执行自定义 JS，并把执行异常转换为 CustomJsError。"""
        try:
            return await asyncio.wait_for(
                page.evaluate(self._js_source),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError as error:
            raise CustomJsError(
                code="execution_failed",
                detail=f"执行超过 {self._timeout_seconds}s",
            ) from error
        except CustomJsError:
            raise
        except Exception as error:  # noqa: BLE001
            raise CustomJsError(
                code="execution_failed",
                detail=str(error),
            ) from error

    async def _retry_empty(self, page: Page) -> Any:
        """页面瞬时为空时等待就绪并重试执行。

        :param page: Playwright 页面对象。
        :return: 最后一次执行结果。
        """
        raw_result: Any = []
        for attempt in range(self._empty_retry_times):
            await self._wait_until_ready(page)
            await asyncio.sleep(self._empty_retry_interval_ms / 1000)
            raw_result = await self._evaluate(page)
            if not isinstance(raw_result, list) or raw_result:
                return raw_result
            logger.debug(
                "自定义 JS 返回空数组，重试 {}/{}：url={}",
                attempt + 1,
                self._empty_retry_times,
                page.url,
            )
        return raw_result

    async def _wait_until_ready(self, page: Page) -> None:
        """等待页面离开 loading 状态，超时后继续重试。"""
        try:
            await page.wait_for_function(
                "document.readyState !== 'loading'",
                timeout=self._ready_timeout_ms,
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待页面就绪超时，继续重试：{}", error)

    @staticmethod
    def _is_blank_page(page: Page) -> bool:
        """判断是否为 ``about:`` 初始页。"""
        return page.url == "about:blank" or page.url.startswith("about:")

    def _locator_for(
        self,
        *,
        page: Page,
        item: dict,
    ) -> Locator | None:
        frame_index = int(item.get("frame_index", 0) or 0)
        frames = page.frames
        frame = (
            frames[frame_index]
            if 0 <= frame_index < len(frames)
            else page.main_frame
        )
        xpath = str(item.get("xpath") or "").strip()
        if xpath:
            if not xpath.startswith(("/", "(", ".")):
                xpath = "/" + xpath
            return frame.locator(f"xpath={xpath}")
        selector = str(item.get("selector") or "").strip()
        if selector:
            return frame.locator(selector)
        css_path = str(item.get("css_path") or "").strip()
        if css_path:
            return frame.locator(css_path)
        return None

    async def _describe(
        self,
        *,
        locator: Locator,
        item: dict,
        index: int,
    ) -> ElementDescriptor:
        tag = str(item.get("tag") or "")
        if not tag:
            tag = await self._safe_evaluate(
                locator,
                "el => el.tagName.toLowerCase()",
                default="",
            )
        role = str(item.get("role") or "")
        name = str(item.get("name") or "").strip()
        if not name:
            name = await self._fallback_name(locator)
        text = str(item.get("text") or "").strip()
        if not text:
            text = await self._safe_inner_text(locator)
        value = str(item.get("value") or "")
        if not value:
            value = await self._safe_input_value(locator)
        checked = bool(item.get("checked", False))
        if not checked:
            try:
                checked = await locator.is_checked()
            except Exception:  # noqa: BLE001
                checked = False
        is_enabled = bool(item.get("is_enabled", True))
        if is_enabled:
            try:
                is_enabled = await locator.is_enabled()
            except Exception:  # noqa: BLE001
                is_enabled = True

        bbox = self._parse_bbox(item.get("bbox"))
        if bbox is None:
            raw_box = await locator.bounding_box()
            if raw_box:
                bbox = BBox(
                    x=raw_box["x"],
                    y=raw_box["y"],
                    width=raw_box["width"],
                    height=raw_box["height"],
                )

        return ElementDescriptor(
            ref="",
            source_ref=f"c{index + 1}",
            role=role,
            name=name[:60],
            tag=tag,
            type=str(item.get("type") or ""),
            label=str(item.get("label") or ""),
            placeholder=str(item.get("placeholder") or ""),
            text=text[:60],
            test_id=str(item.get("test_id") or ""),
            href=str(item.get("href") or ""),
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
            class_name=str(item.get("class_name") or "")[:60],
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

    @staticmethod
    async def _fallback_name(locator: Locator) -> str:
        try:
            aria_label = await locator.get_attribute("aria-label")
        except Exception:  # noqa: BLE001
            aria_label = ""
        if aria_label:
            return aria_label.strip()[:60]
        try:
            text = (await locator.inner_text()).strip()
        except Exception:  # noqa: BLE001
            text = ""
        return text[:60]

    @staticmethod
    async def _safe_inner_text(locator: Locator) -> str:
        try:
            return (await locator.inner_text()).strip()[:60]
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    async def _safe_input_value(locator: Locator) -> str:
        try:
            return await locator.input_value()
        except Exception:  # noqa: BLE001
            return ""

    @staticmethod
    async def _safe_evaluate(
        locator: Locator,
        script: str,
        *,
        default: str,
    ) -> str:
        try:
            value = await locator.evaluate(script)
        except Exception:  # noqa: BLE001
            return default
        return str(value or default)
