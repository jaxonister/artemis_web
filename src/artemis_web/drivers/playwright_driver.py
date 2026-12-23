"""基于 Playwright 的浏览器驱动实现。"""

import asyncio
import base64
import json
import time
import uuid
from collections.abc import Awaitable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from playwright.async_api import (
    Browser,
    BrowserContext,
    Error as PlaywrightError,
    Frame,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)

from artemis_web.config.constants import (
    CUSTOM_JS_FILENAME,
    DEFAULT_ACTION_TIMEOUT_MS,
    DEFAULT_BROWSER_ENGINE,
    DEFAULT_BROWSER_HEADLESS,
    DEFAULT_BROWSER_TIMEOUT_MS,
    DEFAULT_NEW_PAGE_LOAD_TIMEOUT_MS,
    DEFAULT_NEW_PAGE_SETTLE_MS,
    DEFAULT_PAGE_READY_TIMEOUT_MS,
    DEFAULT_SETTLE_INTERVAL_MS,
    DEFAULT_SETTLE_TIMEOUT_MS,
    DEFAULT_VIEWPORT_HEIGHT,
    DEFAULT_VIEWPORT_WIDTH,
)
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType
from artemis_web.drivers.base import BaseWebDriver
from artemis_web.drivers.types import (
    ActionError,
    AlertDescriptor,
    BBox,
    ElementDescriptor,
    PageSnapshot,
)
from artemis_web.perception.alerts import AlertExtractor
from artemis_web.perception.custom_js import (
    CustomJsConfigError,
    CustomJsExtractor,
)
from artemis_web.perception.extractor import (
    DomExtractor,
    is_interactive_element,
)
from artemis_web.perception.locators import LocatorResolver, ResolvedLocator
from artemis_web.perception.stability import wait_for_dom_stable
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_SCROLL_STEP = 600

_HIGHLIGHT_JS = """
({x, y, width, height}) => {
  const existing = document.getElementById('__artemis_web_highlight__');
  if (existing) existing.remove();
  const box = document.createElement('div');
  box.id = '__artemis_web_highlight__';
  Object.assign(box.style, {
    position: 'fixed',
    left: `${x}px`,
    top: `${y}px`,
    width: `${width}px`,
    height: `${height}px`,
    border: '3px solid #ff2d55',
    borderRadius: '3px',
    boxShadow: '0 0 0 2px rgba(255, 45, 85, 0.35)',
    pointerEvents: 'none',
    zIndex: '2147483647',
    boxSizing: 'border-box',
  });
  document.body.appendChild(box);
}
"""

_CLEAR_HIGHLIGHT_JS = """
() => {
  const existing = document.getElementById('__artemis_web_highlight__');
  if (existing) existing.remove();
}
"""

_FIND_CAPTCHA_IMAGE_JS = """
(input) => {
  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    if (rect.width < 20 || rect.height < 10) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const container =
    input.closest('form') || input.parentElement || document.body;
  const images = Array.from(container.querySelectorAll('img')).filter(
    isVisible
  );
  if (!images.length) return null;
  const inputRect = input.getBoundingClientRect();
  images.sort((first, second) => {
    const firstRect = first.getBoundingClientRect();
    const secondRect = second.getBoundingClientRect();
    const firstDistance = Math.abs(firstRect.top - inputRect.top)
      + Math.abs(firstRect.left - inputRect.right);
    const secondDistance = Math.abs(secondRect.top - inputRect.top)
      + Math.abs(secondRect.left - inputRect.right);
    return firstDistance - secondDistance;
  });
  const target = images[0];
  const segments = [];
  let current = target;
  while (current && current.nodeType === 1) {
    const tag = current.tagName.toLowerCase();
    let index = 1;
    let sibling = current.previousElementSibling;
    while (sibling) {
      if (sibling.tagName === current.tagName) index += 1;
      sibling = sibling.previousElementSibling;
    }
    segments.unshift(`${tag}[${index}]`);
    current = current.parentElement;
  }
  return '/' + segments.join('/');
}
"""

_TABLE_TEXT_JS = """
() => {
  const isVisible = (element) => {
    if (!element) return false;
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const tables = Array.from(
    document.querySelectorAll('table, [role="table"], [role="grid"]')
  ).filter(isVisible);
  const lines = [];
  for (const table of tables) {
    const rows = table.querySelectorAll(
      'tr, [role="row"], .oxd-table-row, [class*="table-row"]'
    );
    for (const row of rows) {
      const cells = row.querySelectorAll(
        'th, td, [role="cell"], [role="gridcell"],'
        + ' [role="columnheader"], .oxd-table-cell,'
        + ' [class*="table-cell"]'
      );
      const texts = Array.from(cells)
        .map((cell) => (cell.innerText || '').replace(/\\s+/g, ' ').trim())
        .filter(Boolean);
      if (texts.length) lines.push(texts.join(' | '));
    }
  }
  return lines.join('\\n');
}
"""

_DISMISS_OVERLAYS_JS = """
async ({maxCount}) => {
  const overlaySelector = '[role="dialog"],[aria-modal="true"],'
    + '[class*="modal"],[class*="dialog"],[class*="overlay"],'
    + '[class*="popup"],[class*="mask"]';
  const closeSelectors = [
    '[aria-label*="关闭"]',
    '[aria-label*="close"]',
    '[aria-label*="Close"]',
    'button[class*="close"]',
    '[class*="close"]',
    '[class*="Close"]',
  ];
  const isVisible = (element) => {
    const rect = element.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return false;
    const style = window.getComputedStyle(element);
    return style.display !== 'none' && style.visibility !== 'hidden';
  };
  const hasForm = (element) =>
    Boolean(element.querySelector(
      'input,textarea,select,[contenteditable="true"]'
    ));
  const results = [];
  const seen = new Set();
  for (let index = 0; index < maxCount; index += 1) {
    const candidates = Array.from(
      document.querySelectorAll(overlaySelector)
    ).filter(
      (element) =>
        isVisible(element) && !hasForm(element) && !seen.has(element)
    );
    let clicked = false;
    for (const overlay of candidates) {
      let closeElement = null;
      for (const selector of closeSelectors) {
        try {
          closeElement = overlay.querySelector(selector);
        } catch (error) {
          closeElement = null;
        }
        if (closeElement && isVisible(closeElement)) break;
      }
      if (!closeElement) continue;
      if (closeElement.tagName.toLowerCase() === 'a') continue;
      const text = String(overlay.innerText || '')
        .replace(/\\s+/g, ' ')
        .trim()
        .slice(0, 80);
      seen.add(overlay);
      closeElement.click();
      results.push({
        text,
        className: String(overlay.className || '').slice(0, 60),
      });
      clicked = true;
      await new Promise((resolve) => setTimeout(resolve, 180));
      break;
    }
    if (!clicked) break;
  }
  return results;
}
"""


class PlaywrightDriver(BaseWebDriver):
    """Playwright 异步驱动。"""

    def __init__(
        self,
        *,
        engine: str = DEFAULT_BROWSER_ENGINE,
        headless: bool = DEFAULT_BROWSER_HEADLESS,
        timeout_ms: int = DEFAULT_BROWSER_TIMEOUT_MS,
        viewport_width: int = DEFAULT_VIEWPORT_WIDTH,
        viewport_height: int = DEFAULT_VIEWPORT_HEIGHT,
        trace_dir: Path | None = None,
        video_dir: Path | None = None,
        action_timeout_ms: int = DEFAULT_ACTION_TIMEOUT_MS,
    ) -> None:
        self._engine = engine
        self._headless = headless
        self._timeout_ms = timeout_ms
        self._action_timeout_ms = action_timeout_ms
        self._viewport_width = viewport_width
        self._viewport_height = viewport_height
        self._trace_dir = trace_dir
        self._video_dir = video_dir
        self._custom_js_extractor: CustomJsExtractor | None = None
        if settings.ARTEMIS_WEB_CUSTOM_JS_ENABLED:
            custom_js_path = (
                Path(settings.ARTEMIS_WEB_CUSTOM_JS_DIR)
                / CUSTOM_JS_FILENAME
            )
            if not custom_js_path.is_file():
                raise CustomJsConfigError(
                    f"自定义 JS 文件不存在：{custom_js_path}"
                )
            self._custom_js_extractor = CustomJsExtractor(
                js_source=custom_js_path.read_text(encoding="utf-8")
            )
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._is_tracing = False
        self._ref_counter = 0
        self._last_resolution_strategy: str | None = None
        self._last_refs: list[ElementDescriptor] = []
        self._dialog_messages: list[str] = []
        self._dialog_events: list[dict] = []
        self._pending_dialog_text: str | None = None
        self._alert_extractor = AlertExtractor()
        self._last_alerts: list[AlertDescriptor] = []
        self._page_switch_token = 0
        self._page_switch_tasks: set[asyncio.Task[None]] = set()
        self._page_videos: list[tuple[Page, Any]] = []
        self._highlight_frame: Frame | None = None
        self._last_feedback_ms = 0

    @classmethod
    def from_page(cls, page: Page) -> "PlaywrightDriver":
        """用已有页面构造轻量驱动，主要用于测试。"""
        driver = cls()
        driver._page = page
        driver._context = page.context
        driver._browser = page.context.browser
        return driver

    @property
    def page(self) -> Page:
        """返回当前活动页面。"""
        if self._page is None:
            raise RuntimeError("浏览器尚未启动，请先调用 launch()")
        return self._page

    @property
    def context(self) -> BrowserContext:
        """返回当前浏览器上下文。"""
        if self._context is None:
            raise RuntimeError("浏览器尚未启动，请先调用 launch()")
        return self._context

    @property
    def current_url(self) -> str:
        """返回当前页面 URL。"""
        return self.page.url

    @property
    def is_headless(self) -> bool:
        """当前浏览器是否无头运行。"""
        return self._headless

    @property
    def is_highlight_enabled(self) -> bool:
        """是否在操作元素上绘制红框标记。"""
        return settings.ARTEMIS_WEB_HIGHLIGHT_TARGET

    @property
    def last_feedback_ms(self) -> int:
        """最近一次反馈等待耗时（毫秒）。"""
        return self._last_feedback_ms

    def reset_feedback_timer(self) -> None:
        """重置反馈等待计时，避免把上一步耗时带入当前步骤。"""
        self._last_feedback_ms = 0

    @property
    def last_resolution_strategy(self) -> str | None:
        """最近一次元素解析命中的定位策略。"""
        return self._last_resolution_strategy

    @property
    def dialog_messages(self) -> list[str]:
        """已自动处理的弹窗消息。"""
        return list(self._dialog_messages)

    @property
    def dialog_events(self) -> list[dict]:
        """已处理的对话框类型与消息。"""
        return list(self._dialog_events)

    @property
    def last_alerts(self) -> list[AlertDescriptor]:
        """最近一次提取/反馈等待得到的页面提示。"""
        return list(self._last_alerts)

    def clear_last_alerts(self) -> None:
        """清空最近提示，避免跨动作复用。"""
        self._last_alerts = []

    async def get_alerts(
        self,
        *,
        page: Page | None = None,
    ) -> list[AlertDescriptor]:
        """提取页面可见提示。

        :param page: 指定页面；默认使用当前活动页面。
        :return: 提示列表。
        """
        target = page or self.page
        alerts = await self._alert_extractor.extract(target)
        self._last_alerts = alerts
        return alerts

    async def wait_for_feedback(
        self,
        *,
        before_url: str,
        timeout_ms: int,
        early_exit_on_dom_change: bool = False,
        before_signature: str | None = None,
    ) -> list[AlertDescriptor]:
        """等待导航、可见提示或 DOM 变化。

        :param before_url: 动作前的 URL。
        :param timeout_ms: 最长等待毫秒数。
        :param early_exit_on_dom_change: DOM 变化时是否提前结束（普通点击）。
        :param before_signature: 动作前的 DOM 签名；缺省时在调用时采样。
        :return: 出现提示时返回提示列表；导航/变化/超时返回空列表。
        """
        started = time.monotonic()
        try:
            deadline = started + timeout_ms / 1000
            if early_exit_on_dom_change:
                baseline = (
                    before_signature
                    if before_signature is not None
                    else await self._quick_dom_signature()
                )
            else:
                baseline = None
            while True:
                alerts = await self.get_alerts()
                if alerts:
                    return alerts
                if self.page.url != before_url:
                    self._last_alerts = []
                    return []
                if (
                    baseline is not None
                    and await self._quick_dom_signature() != baseline
                ):
                    return []
                if time.monotonic() >= deadline:
                    return []
                await asyncio.sleep(0.15)
        finally:
            self._last_feedback_ms = int(
                (time.monotonic() - started) * 1000
            )

    async def _quick_dom_signature(self) -> str:
        """返回轻量 DOM 签名，用于判断点击后页面是否发生变化。"""
        try:
            return str(
                await self.page.evaluate(
                    "() => `${document.querySelectorAll('*').length}:"
                    "${document.body ? document.body.textContent.length : 0}`"
                )
            )
        except Exception:  # noqa: BLE001
            return ""

    async def _scroll_signature(self, page: Page) -> str:
        """返回页面与滚动容器的滚动位置签名。"""
        try:
            return str(
                await page.evaluate(
                    """() => {
                      const parts = [];
                      const doc = document.scrollingElement
                        || document.documentElement;
                      if (doc) {
                        parts.push(
                          `doc:${Math.round(doc.scrollTop)}:`
                          + `${Math.round(doc.scrollLeft)}`
                        );
                      }
                      let index = 0;
                      for (const element of document.querySelectorAll('*')) {
                        index += 1;
                        if (element.scrollTop || element.scrollLeft) {
                          parts.push(
                            `${index}:${Math.round(element.scrollTop)}:`
                            + `${Math.round(element.scrollLeft)}`
                          );
                        }
                      }
                      return parts.join('|');
                    }"""
                )
            )
        except Exception:  # noqa: BLE001
            return ""

    async def launch(self) -> None:
        """启动浏览器并创建上下文。"""
        self._playwright = await async_playwright().start()
        browser_type = getattr(self._playwright, self._engine)
        self._browser = await browser_type.launch(headless=self._headless)

        context_options: dict[str, Any] = {
            "viewport": {
                "width": self._viewport_width,
                "height": self._viewport_height,
            }
        }
        if self._video_dir is not None:
            self._video_dir.mkdir(parents=True, exist_ok=True)
            context_options["record_video_dir"] = str(self._video_dir)

        self._context = await self._browser.new_context(**context_options)
        self._page = await self._context.new_page()
        self._page.set_default_timeout(self._timeout_ms)
        self._remember_page_video(self._page)
        self._context.on("page", self._on_new_page)
        self._page.on("dialog", self._on_dialog)

        if self._trace_dir is not None:
            await self.start_trace()

    def _on_new_page(self, page: Page) -> None:
        """新标签页出现后，等待其加载完成再切换。

        新页刚创建时文档为空，立刻切换会让紧接着的页面快照
        抽到空元素；因此这里先等 ``load`` 事件与一小段渲染时间。
        关闭 ``ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE`` 时只登记新页不切换。
        """
        page.on("dialog", self._on_dialog)
        self._remember_page_video(page)
        if not settings.ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE:
            logger.info("新标签页未自动切换（开关关闭）：{}", page.url)
            return
        self._page_switch_token += 1
        token = self._page_switch_token
        task = asyncio.create_task(
            self._switch_to_new_page(page=page, token=token)
        )
        self._page_switch_tasks.add(task)
        task.add_done_callback(self._page_switch_tasks.discard)

    async def _switch_to_new_page(self, *, page: Page, token: int) -> None:
        """等待新标签页加载完成后切换为当前页。

        :param page: 新创建的标签页。
        :param token: 切换序号，只有最新一次切换才生效。
        """
        try:
            await page.wait_for_load_state(
                "load",
                timeout=DEFAULT_NEW_PAGE_LOAD_TIMEOUT_MS,
            )
        except Exception as error:  # noqa: BLE001
            logger.warning(
                "新标签页等待 load 超时，仍尝试切换：{}，原因：{}",
                page.url,
                error,
            )
        if page.is_closed():
            return
        await asyncio.sleep(DEFAULT_NEW_PAGE_SETTLE_MS / 1000)
        if token != self._page_switch_token:
            return
        self._page = page
        logger.info("已切换到新标签页：{}", page.url)

    def _remember_page_video(self, page: Page) -> None:
        """记录页面与其录屏对象，供关闭时生成录屏清单。"""
        try:
            video = page.video
        except Exception:  # noqa: BLE001
            video = None
        if video is not None:
            self._page_videos.append((page, video))

    async def _write_video_manifest(
        self,
        *,
        page_urls: dict[int, str] | None = None,
        active_page_id: int | None = None,
    ) -> None:
        """写入录屏清单，标记当前活动页面对应的录屏。

        Playwright 为每个标签页单独录制视频；报告需要知道哪一个是
        当前活动页，否则多标签页任务会展示最早（通常是旧页面）的录屏。
        关闭上下文前先缓存页面 URL，避免上下文关闭后无法读取。
        """
        if self._video_dir is None or not self._page_videos:
            return
        entries: list[dict] = []
        urls = page_urls or {}
        for page, video in self._page_videos:
            try:
                path = Path(await video.path())
            except Exception:  # noqa: BLE001
                continue
            video_parent = self._video_dir.parent.resolve()
            try:
                relative = path.resolve().relative_to(video_parent)
            except ValueError:
                relative = Path(path.name)
            if page_urls is not None:
                url = urls.get(id(video), "")
            else:
                try:
                    url = page.url
                except Exception:  # noqa: BLE001
                    url = ""
            if active_page_id is not None:
                is_active = id(page) == active_page_id
            else:
                is_active = page is self._page
            entries.append(
                {
                    "file": str(relative).replace("\\", "/"),
                    "url": url,
                    "is_active": is_active,
                }
            )
        if not entries:
            return
        manifest = self._video_dir.parent / "videos.json"
        try:
            manifest.write_text(
                json.dumps(
                    {"videos": entries},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        except Exception as error:  # noqa: BLE001
            logger.warning("写入录屏清单失败：{}", error)

    def _on_dialog(self, dialog) -> None:
        """接受弹窗并记录消息；prompt 可携带待输入文本。"""
        self._dialog_messages.append(dialog.message)
        self._dialog_events.append(
            {"type": dialog.type, "message": dialog.message}
        )
        prompt_text = self._pending_dialog_text
        self._pending_dialog_text = None
        if dialog.type == "prompt" and prompt_text is not None:
            asyncio.create_task(dialog.accept(prompt_text))
        else:
            asyncio.create_task(dialog.accept())

    @staticmethod
    async def _close_step(
        name: str,
        awaitable: Awaitable[Any],
        timeout_seconds: float,
    ) -> None:
        """执行关闭步骤，超时后放弃等待，避免进程被挂起的协程拖住。"""
        task = asyncio.create_task(awaitable)
        done, pending = await asyncio.wait(
            {task},
            timeout=timeout_seconds,
        )
        if pending:
            task.cancel()
            logger.warning(
                "关闭步骤超时：{}（{} 秒），已放弃等待",
                name,
                timeout_seconds,
            )
            return
        try:
            task.result()
        except Exception as error:  # noqa: BLE001
            logger.warning("关闭步骤失败：{}：{}", name, error)

    async def close(self) -> None:
        """停止 trace 并关闭浏览器。

        先关闭上下文再读取录屏路径；每一步都有超时保护，
        避免活动页面或视频收尾导致调用进程长时间挂起。
        """
        for task in list(self._page_switch_tasks):
            task.cancel()
        self._page_switch_tasks.clear()
        close_timeout = settings.ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS
        page_urls: dict[int, str] = {}
        for page, video in self._page_videos:
            try:
                page_urls[id(video)] = page.url
            except Exception:  # noqa: BLE001
                page_urls[id(video)] = ""
        active_page_id = id(self._page) if self._page is not None else None
        if self._is_tracing:
            await self._close_step(
                "停止 trace",
                self.stop_trace(),
                close_timeout,
            )
        if self._context is not None:
            context = self._context
            self._context = None
            await self._close_step(
                "关闭浏览器上下文",
                context.close(),
                close_timeout,
            )
        await self._close_step(
            "写入录屏清单",
            self._write_video_manifest(
                page_urls=page_urls,
                active_page_id=active_page_id,
            ),
            close_timeout,
        )
        if self._browser is not None:
            browser = self._browser
            self._browser = None
            await self._close_step(
                "关闭浏览器",
                browser.close(),
                close_timeout,
            )
        if self._playwright is not None:
            playwright = self._playwright
            self._playwright = None
            await self._close_step(
                "停止 Playwright",
                playwright.stop(),
                close_timeout,
            )
        self._page = None


    async def navigate(self, url: str) -> None:
        """导航到指定 URL。"""
        try:
            await self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.NAVIGATION_ERROR,
                message=f"导航失败：{url}，原因：{error}",
            ) from error
        await self._auto_dismiss_overlays()

    async def snapshot(
        self,
        *,
        screenshot: bool = False,
    ) -> PageSnapshot:
        """采集当前页面快照。

        :param screenshot: 是否附带截图。
        :return: 页面快照。
        """
        # 快照全过程锁定同一个页面对象：新标签页可能在稳定等待期间
        # 出现并触发切换，若各处重新读取 self.page，会出现
        # “等待旧页、抽取新页”的错位，抽到刚打开尚未渲染的空 DOM。
        page = self.page
        await self._wait_for_page_ready(page)
        is_stable = await wait_for_dom_stable(
            page,
            timeout_ms=DEFAULT_SETTLE_TIMEOUT_MS,
            interval_ms=DEFAULT_SETTLE_INTERVAL_MS,
        )
        if self._custom_js_extractor is not None:
            raw_elements = await self._custom_js_extractor.extract(page)
            filtered_elements = raw_elements
            dropped_refs: list[str] = []
            extraction_mode = "custom_js"
            custom_js_sha256 = self._custom_js_extractor.sha256
            truncated_by_cap = False
            cap_interactive = 0
            cap_text = 0
        else:
            extractor = DomExtractor(
                max_interactive_elements=(
                    settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
                ),
                max_text_elements=(
                    settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS
                ),
            )
            raw_elements = await extractor.extract(page)
            filtered_elements = raw_elements
            dropped_refs = []
            extraction_mode = "builtin"
            custom_js_sha256 = ""
            cap_interactive = (
                settings.ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS
            )
            cap_text = settings.ARTEMIS_WEB_MAX_TEXT_ELEMENTS

        interactive_count = sum(
            1 for element in filtered_elements
            if is_interactive_element(element)
        )
        text_count = len(filtered_elements) - interactive_count
        if extraction_mode == "builtin":
            truncated_by_cap = (
                interactive_count >= cap_interactive
                or text_count >= cap_text
            )

        # 逐元素复用 ref：同一个元素在多次快照间保持同一编号，页面局部的
        # 轮播/广告变化不会让整批 ref 重新分配。身份包含定位与语义特征，
        # 元素内容变了就分配新 ref，避免用旧 ref 误点新元素。
        previous_refs: dict[tuple, str] = {}
        for previous in self._last_refs:
            previous_refs.setdefault(
                self._element_identity(previous),
                previous.ref,
            )
        next_ref = self._ref_counter + 1
        elements: list[ElementDescriptor] = []
        for element in filtered_elements:
            reused_ref = previous_refs.pop(
                self._element_identity(element),
                None,
            )
            if reused_ref is None:
                reused_ref = f"e{next_ref}"
                next_ref += 1
            elements.append(
                element.model_copy(update={"ref": reused_ref})
            )
        self._ref_counter = next_ref - 1
        self._last_refs = elements

        title = await page.title()
        scroll_signature = await self._scroll_signature(page)
        screenshot_base64 = ""
        if screenshot:
            screenshot_bytes = await page.screenshot()
            screenshot_base64 = base64.b64encode(screenshot_bytes).decode("utf-8")

        alerts = await self.get_alerts(page=page)
        return PageSnapshot(
            url=page.url,
            title=title,
            elements=elements,
            alerts=alerts,
            scroll_signature=scroll_signature,
            screenshot_base64=screenshot_base64,
            width=self._viewport_width,
            height=self._viewport_height,
            snapshot_id=uuid.uuid4().hex,
            extracted_count=len(raw_elements),
            dropped_count=len(raw_elements) - len(filtered_elements),
            extraction_mode=extraction_mode,
            custom_js_sha256=custom_js_sha256,
            dropped_refs=dropped_refs,
            settle_timeout=not is_stable,
            interactive_count=interactive_count,
            text_count=text_count,
            truncated_by_cap=truncated_by_cap,
            cap_interactive=cap_interactive,
            cap_text=cap_text,
        )

    @staticmethod
    def _element_identity(element: ElementDescriptor) -> tuple:
        """返回元素跨快照的身份键，用于复用 ref。

        身份包含标签、唯一定位、角色与名称：定位保证指向同一节点，
        角色/名称保证节点内容没被换掉（例如轮播切换后同一位置换了一个
        不同文本的链接），内容变化时身份不同、分配新 ref。

        :param element: 元素描述符。
        :return: 可哈希的身份元组。
        """
        locator = element.xpath or element.css_path
        return (
            element.tag,
            locator,
            element.role,
            element.name,
            element.frame_index,
        )

    async def highlight_element(self, element: ElementDescriptor) -> None:
        """在目标元素上绘制红框，用于截图与有头模式观察。"""
        if not settings.ARTEMIS_WEB_HIGHLIGHT_TARGET:
            return
        if element.bbox is None:
            return
        frame = self._frame_by_index(element.frame_index)
        try:
            await frame.evaluate(
                _HIGHLIGHT_JS,
                {
                    "x": element.bbox.x,
                    "y": element.bbox.y,
                    "width": element.bbox.width,
                    "height": element.bbox.height,
                },
            )
            self._highlight_frame = frame
        except Exception as error:  # noqa: BLE001
            logger.debug("绘制元素红框失败：{}", error)

    async def clear_highlight(self) -> None:
        """移除元素红框标记。"""
        frame = self._highlight_frame
        self._highlight_frame = None
        if frame is None:
            return
        try:
            await frame.evaluate(_CLEAR_HIGHLIGHT_JS)
        except Exception:  # noqa: BLE001
            pass

    async def capture_screenshot_base64(self) -> str:
        """截取当前页面并返回 base64 PNG。"""
        screenshot_bytes = await self.page.screenshot()
        return base64.b64encode(screenshot_bytes).decode("utf-8")

    async def capture_element_screenshot_base64(
        self,
        element: ElementDescriptor,
    ) -> str:
        """截取元素并返回 base64 PNG。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法截图",
            )
        data = await resolved.locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def capture_selector_screenshot_base64(
        self,
        *,
        selector: str | None = None,
        xpath: str | None = None,
    ) -> str:
        """按选择器或 XPath 截取元素并返回 base64 PNG。"""
        if xpath:
            value = xpath if xpath.startswith(("/", "(", ".")) else "/" + xpath
            locator = self.page.locator(f"xpath={value}")
        elif selector:
            locator = self.page.locator(selector)
        else:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="OCR 需要 ref / selector / xpath 之一",
            )
        if await locator.count() != 1:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="OCR 目标图片不存在或不唯一",
            )
        data = await locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def capture_captcha_image_base64(
        self,
        input_element: ElementDescriptor,
    ) -> str:
        """查找验证码输入框附近的图片并截图。"""
        resolved = await self._resolve(input_element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"验证码输入框 {input_element.ref} 无法定位",
            )
        try:
            xpath = await resolved.locator.evaluate(
                _FIND_CAPTCHA_IMAGE_JS
            )
        except Exception as error:  # noqa: BLE001
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"查找验证码图片失败：{error}",
            ) from error
        if not xpath:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="未找到验证码输入框附近的图片",
            )
        frame = self._frame_by_index(input_element.frame_index)
        locator = frame.locator(f"xpath={xpath}")
        if await locator.count() != 1:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="验证码图片定位不唯一",
            )
        data = await locator.screenshot(type="jpeg", quality=90)
        return base64.b64encode(data).decode("utf-8")

    async def dismiss_overlays(
        self,
        *,
        max_count: int = 5,
    ) -> list[dict]:
        """关闭当前所有非表单类弹窗。

        含输入框/下拉/可编辑区域的弹窗会被保留，避免误关登录、
        验证码或任务表单。

        :param max_count: 最多关闭数量。
        :return: 已关闭弹窗的描述列表。
        """
        dismissed: list[dict] = []
        for frame_index, frame in enumerate(self.page.frames):
            try:
                results = await frame.evaluate(
                    _DISMISS_OVERLAYS_JS,
                    {"maxCount": max_count},
                )
            except Exception as error:  # noqa: BLE001
                logger.debug(
                    "关闭弹窗失败，跳过 frame：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            for item in results or []:
                if isinstance(item, dict):
                    dismissed.append(
                        {**item, "frame_index": frame_index}
                    )
        if dismissed:
            await asyncio.sleep(0.2)
        return dismissed

    async def _auto_dismiss_overlays(self) -> None:
        """按配置在导航/刷新后自动关闭非表单弹窗。"""
        if not settings.ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS:
            return
        try:
            dismissed = await self.dismiss_overlays()
        except Exception as error:  # noqa: BLE001
            logger.debug("自动关闭弹窗失败：{}", error)
            return
        if dismissed:
            logger.info("自动关闭 {} 个弹窗", len(dismissed))

    async def _wait_for_page_ready(self, page: Page) -> None:
        """等待页面离开 loading 状态；超时后继续快照。

        导航后的重定向链或 SPA 首屏可能仍处于 ``loading``，
        此时 DOM 稳定但内容为空，直接抽取会得到低质量快照。

        :param page: 当前页面对象。
        """
        try:
            await page.wait_for_function(
                "document.readyState !== 'loading'",
                timeout=DEFAULT_PAGE_READY_TIMEOUT_MS,
            )
        except Exception as error:  # noqa: BLE001
            logger.debug("等待页面就绪超时，继续快照：{}", error)

    async def _resolve(
        self,
        element: ElementDescriptor,
        *,
        allow_coordinate: bool = False,
    ) -> ResolvedLocator:
        resolver = LocatorResolver(page=self.page)
        resolved = await resolver.resolve(
            element,
            allow_coordinate=allow_coordinate,
        )
        self._last_resolution_strategy = resolved.strategy
        return resolved

    @staticmethod
    def _center(bbox_x: float, bbox_y: float, width: float, height: float) -> tuple[float, float]:
        return bbox_x + width / 2, bbox_y + height / 2

    def _frame_by_index(self, frame_index: int):
        frames = self.page.frames
        if 0 <= frame_index < len(frames):
            return frames[frame_index]
        return self.page.main_frame

    async def _frame_offset(self, frame_index: int) -> tuple[float, float]:
        frame = self._frame_by_index(frame_index)
        if frame == self.page.main_frame:
            return (0.0, 0.0)
        try:
            frame_element = await frame.frame_element()
            box = await frame_element.bounding_box()
        except Exception:  # noqa: BLE001
            return (0.0, 0.0)
        if not box:
            return (0.0, 0.0)
        return (box["x"], box["y"])

    async def _coordinate_click(
        self,
        *,
        element: ElementDescriptor,
        bbox: BBox,
        frame_index: int,
    ) -> None:
        frame = self._frame_by_index(frame_index)
        local_x, local_y = self._center(
            bbox.x,
            bbox.y,
            bbox.width,
            bbox.height,
        )
        if element.css_path:
            try:
                hit = await frame.evaluate(
                    "({x, y, selector}) => {"
                    " const el = document.elementFromPoint(x, y);"
                    " return !!el && el.matches(selector);"
                    "}",
                    {"x": local_x, "y": local_y, "selector": element.css_path},
                )
            except Exception:  # noqa: BLE001
                hit = False
            if not hit:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=(
                        f"坐标兜底校验失败：{element.ref} 当前位置没有命中目标元素"
                    ),
                )
        offset_x, offset_y = await self._frame_offset(frame_index)
        await self.click_xy(local_x + offset_x, local_y + offset_y)

    @staticmethod
    def _classify_error(message: str) -> ErrorType:
        """根据 Playwright 错误文本推断更精确的错误类型。"""
        lowered = message.lower()
        if (
            "intercepts pointer events" in lowered
            or "not receiving pointer events" in lowered
        ):
            return ErrorType.COVERED
        if "not visible" in lowered or "outside of the viewport" in lowered:
            return ErrorType.NOT_VISIBLE
        if "detached" in lowered:
            return ErrorType.STALE_REF
        return ErrorType.UNKNOWN

    @contextmanager
    def _action_guard(
        self,
        *,
        action_name: str,
        element: ElementDescriptor | None = None,
    ) -> Iterator[None]:
        """把 Playwright 异常统一转换为 ActionError。"""
        target = f" {element.ref}" if element is not None else ""
        try:
            yield
        except ActionError:
            raise
        except PlaywrightTimeoutError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=(
                    classified
                    if classified != ErrorType.UNKNOWN
                    else ErrorType.TIMEOUT
                ),
                message=f"{action_name}{target} 超时：{error}",
            ) from error
        except PlaywrightError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=classified,
                message=f"{action_name}{target} 失败：{error}",
            ) from error

    async def click(
        self,
        element: ElementDescriptor,
        *,
        force: bool = False,
        allow_coordinate: bool | None = None,
        wait_feedback: bool = True,
        dialog_text: str | None = None,
    ) -> None:
        """点击元素。

        坐标兜底默认只在描述符 ``allows_coordinate_fallback`` 为真（canvas）时启用。
        普通点击使用较短的反馈等待并支持 DOM 变化提前结束；提交类按钮
        仍等待完整反馈超时。``dialog_text`` 用于点击后触发的 prompt 对话框。
        """
        self._pending_dialog_text = dialog_text
        coordinate_allowed = (
            element.allows_coordinate_fallback
            if allow_coordinate is None
            else allow_coordinate
        )
        before_url = self.current_url
        is_submit = self._is_submit_like(element)
        before_signature = (
            None
            if is_submit
            else await self._quick_dom_signature()
        )
        resolved = await self._resolve(
            element,
            allow_coordinate=coordinate_allowed,
        )
        await self._ensure_not_covered(element)
        try:
            if resolved.locator is None and resolved.bbox is not None:
                await self._coordinate_click(
                    element=element,
                    bbox=resolved.bbox,
                    frame_index=resolved.frame_index,
                )
            else:
                assert resolved.locator is not None
                await resolved.locator.scroll_into_view_if_needed(
                    timeout=self._action_timeout_ms,
                )
                await resolved.locator.click(
                    force=force,
                    timeout=self._action_timeout_ms,
                )
        except PlaywrightTimeoutError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=(
                    classified
                    if classified != ErrorType.UNKNOWN
                    else ErrorType.TIMEOUT
                ),
                message=f"点击元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=self._classify_error(str(error)),
                message=f"点击元素 {element.ref} 失败：{error}",
            ) from error
        if wait_feedback:
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=(
                    settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS
                    if is_submit
                    else settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS
                ),
                early_exit_on_dom_change=not is_submit,
                before_signature=before_signature,
            )

    @staticmethod
    def _is_submit_like(element: ElementDescriptor) -> bool:
        """判断点击目标是否可能提交表单。"""
        type_value = str(element.type or "").lower()
        tag = str(element.tag or "").lower()
        if type_value == "submit":
            return True
        if tag == "button" and type_value in {"", "submit"}:
            return True
        if tag == "input" and type_value == "submit":
            return True
        return False

    async def fill(
        self,
        element: ElementDescriptor,
        text: str,
        *,
        submit: bool = False,
    ) -> None:
        """向输入框填入文本。"""
        before_url = self.current_url
        resolved = await self._resolve(element, allow_coordinate=False)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=(
                    f"输入框 {element.ref}（{element.name}）无法定位，"
                    "填写动作不使用坐标兜底"
                ),
            )
        try:
            input_type = (
                await resolved.locator.get_attribute("type") or ""
            ).lower()
            if input_type == "range":
                await resolved.locator.evaluate(
                    """(element, value) => {
                        element.value = String(value);
                        element.dispatchEvent(
                            new Event('input', {bubbles: true})
                        );
                        element.dispatchEvent(
                            new Event('change', {bubbles: true})
                        );
                    }""",
                    text,
                )
            else:
                await resolved.locator.fill(
                    text,
                    timeout=self._action_timeout_ms,
                )
            if submit:
                await resolved.locator.press(
                    "Enter",
                    timeout=self._action_timeout_ms,
                )
                await self.wait_for_feedback(
                    before_url=before_url,
                    timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
                )
        except PlaywrightTimeoutError as error:
            classified = self._classify_error(str(error))
            raise ActionError(
                error_type=(
                    classified
                    if classified != ErrorType.UNKNOWN
                    else ErrorType.TIMEOUT
                ),
                message=f"填写元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=self._classify_error(str(error)),
                message=f"填写元素 {element.ref} 失败：{error}",
            ) from error

    async def type_text(
        self,
        element: ElementDescriptor,
        text: str,
        *,
        clear_first: bool = True,
        delay_ms: int = 50,
    ) -> None:
        """聚焦后逐字输入，触发 keydown/keyup/input 事件。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"输入元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="逐字输入", element=element):
            await resolved.locator.click(
                timeout=self._action_timeout_ms,
            )
            if clear_first:
                await resolved.locator.fill(
                    "",
                    timeout=self._action_timeout_ms,
                )
            if hasattr(resolved.locator, "press_sequentially"):
                await resolved.locator.press_sequentially(
                    text,
                    delay=delay_ms,
                    timeout=self._action_timeout_ms,
                )
            else:
                await resolved.locator.type(
                    text,
                    delay=delay_ms,
                    timeout=self._action_timeout_ms,
                )

    async def clear_input(self, element: ElementDescriptor) -> None:
        """清空输入框或可编辑区域。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="清空", element=element):
            await resolved.locator.fill(
                "",
                timeout=self._action_timeout_ms,
            )

    async def focus(self, element: ElementDescriptor) -> None:
        """聚焦元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="聚焦", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )

    async def focus_and_clear(self, element: ElementDescriptor) -> None:
        """聚焦并清空。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="聚焦并清空", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )
            await resolved.locator.fill(
                "",
                timeout=self._action_timeout_ms,
            )

    async def erase(self, element: ElementDescriptor, *, chars: int = 1) -> None:
        """删除指定数量的字符。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="删除字符", element=element):
            await resolved.locator.focus(
                timeout=self._action_timeout_ms,
            )
            for _ in range(max(1, chars)):
                await resolved.locator.press(
                    "Backspace",
                    timeout=self._action_timeout_ms,
                )

    async def upload(
        self,
        element: ElementDescriptor,
        files: list[str],
    ) -> None:
        """选择文件上传。"""
        resolved_paths = [
            Path(file).expanduser().resolve() for file in files
        ]
        missing = [str(path) for path in resolved_paths if not path.is_file()]
        if missing:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"上传文件不存在：{missing}",
            )
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="上传文件", element=element):
            await resolved.locator.set_input_files(
                [str(path) for path in resolved_paths],
                timeout=self._action_timeout_ms,
            )

    async def long_press(
        self,
        element: ElementDescriptor,
        *,
        duration_ms: int = 800,
    ) -> None:
        """长按元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="长按", element=element):
            await resolved.locator.click(
                delay=duration_ms,
                timeout=self._action_timeout_ms,
            )

    async def double_click(self, element: ElementDescriptor) -> None:
        """双击元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="双击", element=element):
            await resolved.locator.dblclick(
                timeout=self._action_timeout_ms,
            )

    async def right_click(self, element: ElementDescriptor) -> None:
        """右键点击元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="右键", element=element):
            await resolved.locator.click(
                button="right",
                timeout=self._action_timeout_ms,
            )

    async def drag(
        self,
        from_element: ElementDescriptor,
        to_element: ElementDescriptor,
        *,
        duration_ms: int = 500,
    ) -> None:
        """把元素拖拽到另一个元素。"""
        from_resolved = await self._resolve(from_element)
        to_resolved = await self._resolve(to_element)
        if from_resolved.locator is None or to_resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message="拖拽源或目标无法定位",
            )
        with self._action_guard(action_name="拖拽", element=from_element):
            await from_resolved.locator.drag_to(
                to_resolved.locator,
                timeout=self._action_timeout_ms,
            )

    async def swipe(
        self,
        *,
        element: ElementDescriptor | None = None,
        direction: str = "up",
        distance_percent: int = 60,
        duration_ms: int = 500,
    ) -> None:
        """执行页面或容器滑动手势。"""
        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            box = await resolved.locator.bounding_box()
            if not box:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 没有可用包围盒",
                )
            offset_x, offset_y = await self._frame_offset(
                resolved.frame_index
            )
            center_x = box["x"] + box["width"] / 2 + offset_x
            center_y = box["y"] + box["height"] / 2 + offset_y
            half_width = box["width"] * distance_percent / 200
            half_height = box["height"] * distance_percent / 200
        else:
            viewport = self.page.viewport_size or {
                "width": self._viewport_width,
                "height": self._viewport_height,
            }
            center_x = viewport["width"] / 2
            center_y = viewport["height"] / 2
            half_width = viewport["width"] * distance_percent / 200
            half_height = viewport["height"] * distance_percent / 200

        if direction == "up":
            start = (center_x, center_y + half_height)
            end = (center_x, center_y - half_height)
        elif direction == "down":
            start = (center_x, center_y - half_height)
            end = (center_x, center_y + half_height)
        elif direction == "left":
            start = (center_x + half_width, center_y)
            end = (center_x - half_width, center_y)
        else:
            start = (center_x - half_width, center_y)
            end = (center_x + half_width, center_y)

        steps = max(1, int(duration_ms / 30))
        with self._action_guard(action_name="滑动", element=element):
            await self.page.mouse.move(*start)
            await self.page.mouse.down()
            await self.page.mouse.move(*end, steps=steps)
            await self.page.mouse.up()

    async def history(self, direction: str) -> None:
        """浏览器前进/后退。"""
        with self._action_guard(action_name="浏览历史"):
            if direction == "back":
                await self.page.go_back()
            else:
                await self.page.go_forward()

    async def reload(self) -> None:
        """刷新页面。"""
        with self._action_guard(action_name="刷新页面"):
            await self.page.reload(wait_until="domcontentloaded")
        await self._auto_dismiss_overlays()

    async def list_tabs(self) -> list[dict]:
        """列出所有标签页。"""
        tabs: list[dict] = []
        for index, page in enumerate(self.context.pages):
            try:
                title = await page.title()
            except Exception:  # noqa: BLE001
                title = ""
            tabs.append(
                {
                    "index": index,
                    "url": page.url,
                    "title": title,
                    "is_active": page is self.page,
                }
            )
        return tabs

    async def new_tab(self, url: str | None = None):
        """新建标签页并切换过去。"""
        new_page = await self.context.new_page()
        new_page.set_default_timeout(self._timeout_ms)
        new_page.on("dialog", self._on_dialog)
        if url:
            await new_page.goto(url, wait_until="domcontentloaded")
        self._page = new_page
        return new_page

    async def switch_tab(self, index: int) -> None:
        """切换到指定标签页。"""
        pages = self.context.pages
        if not 0 <= index < len(pages):
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"标签页索引越界：{index}",
            )
        # 显式切换优先，作废尚未完成的新页自动切换任务。
        self._page_switch_token += 1
        self._page = pages[index]
        await self._page.bring_to_front()

    async def close_tab(self, index: int | None = None) -> None:
        """关闭指定标签页。"""
        pages = self.context.pages
        if len(pages) <= 1:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="不能关闭最后一个标签页",
            )
        if index is None:
            target = self.page
        elif 0 <= index < len(pages):
            target = pages[index]
        else:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"标签页索引越界：{index}",
            )
        await target.close()
        remaining = [
            page for page in self.context.pages if not page.is_closed()
        ]
        if remaining:
            self._page = remaining[-1]

    async def wait_for(
        self,
        *,
        kind: str,
        element: ElementDescriptor | None = None,
        value: str | None = None,
        seconds: float = 1.0,
        timeout_ms: int = 5000,
    ) -> None:
        """等待时间或页面条件。"""
        if kind == "seconds":
            await asyncio.sleep(max(0.0, seconds))
            return
        if kind == "network_idle":
            with self._action_guard(action_name="等待网络空闲"):
                await self.page.wait_for_load_state(
                    "networkidle",
                    timeout=timeout_ms,
                )
            return
        if kind == "url":
            with self._action_guard(action_name="等待 URL"):
                await self.page.wait_for_url(
                    f"**{value or ''}**",
                    timeout=timeout_ms,
                )
            return
        if kind in ("element_visible", "element_hidden"):
            if element is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"等待条件 {kind} 缺少目标元素",
                )
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            state = (
                "visible"
                if kind == "element_visible"
                else "hidden"
            )
            with self._action_guard(
                action_name="等待元素",
                element=element,
            ):
                await resolved.locator.wait_for(
                    state=state,
                    timeout=timeout_ms,
                )
            return
        if kind == "text":
            with self._action_guard(action_name="等待文本"):
                await self.page.get_by_text(
                    value or "",
                    exact=False,
                ).first.wait_for(
                    state="visible",
                    timeout=timeout_ms,
                )
            return
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知等待条件：{kind}",
        )

    async def read(
        self,
        *,
        kind: str,
        element: ElementDescriptor | None = None,
        attribute: str | None = None,
        frame_index: int | None = None,
    ) -> str:
        """读取页面或元素信息。

        :param kind: 读取类型。
        :param element: 目标元素；页面级读取时为空。
        :param attribute: 读取属性名。
        :param frame_index: 读取 iframe 正文/表格时的 frame 序号。
        """
        if kind == "title":
            return await self.page.title()
        if kind == "url":
            return self.page.url
        if kind == "alerts":
            alerts = await self.get_alerts()
            if not alerts:
                return ""
            return "\n".join(
                f"[{alert.level}] {alert.text}" for alert in alerts
            )
        if kind == "text" and element is None:
            frame = (
                self._frame_by_index(frame_index)
                if frame_index is not None
                else self.page.main_frame
            )
            with self._action_guard(action_name="读取页面正文"):
                page_text = await frame.evaluate(
                    """() => {
                      const candidates = Array.from(document.querySelectorAll(
                        '.modal-outer-container, [role="dialog"],'
                        + ' [aria-modal="true"], dialog[open]'
                      ));
                      const modal = candidates.find((element) => {
                        const style = window.getComputedStyle(element);
                        const rect = element.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0
                          && style.display !== 'none'
                          && style.visibility !== 'hidden'
                          && (element.innerText || '').trim();
                      });
                      return (
                        modal ? modal.innerText : document.body.innerText
                      ) || "";
                    }"""
                )
            return str(page_text)[:10000]
        if kind == "table":
            frame = (
                self._frame_by_index(frame_index)
                if frame_index is not None
                else self.page.main_frame
            )
            with self._action_guard(action_name="读取表格"):
                table_text = await frame.evaluate(_TABLE_TEXT_JS)
            return str(table_text)[:6000]
        if element is None:
            if kind == "count":
                return str(await self.page.locator("body *").count())
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"读取条件 {kind} 缺少目标元素",
            )
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        locator = resolved.locator
        with self._action_guard(action_name="读取", element=element):
            if kind == "text":
                return await locator.inner_text()
            if kind == "value":
                return await locator.input_value()
            if kind == "attribute":
                if not attribute:
                    raise ActionError(
                        error_type=ErrorType.UNKNOWN,
                        message="读取属性缺少 attribute",
                    )
                return (await locator.get_attribute(attribute)) or ""
            if kind == "count":
                return str(await locator.count())
        raise ActionError(
            error_type=ErrorType.UNKNOWN,
            message=f"未知读取类型：{kind}",
        )

    async def _ensure_not_covered(
        self,
        element: ElementDescriptor,
    ) -> None:
        """目标被弹窗遮挡时快速返回 covered，而不是等待超时。"""
        if element.bbox is None:
            return
        frame = self._frame_by_index(element.frame_index)
        point_x = element.bbox.x + element.bbox.width / 2
        point_y = element.bbox.y + element.bbox.height / 2
        xpath_value = element.xpath
        if xpath_value and not xpath_value.startswith(("/", "(", ".")):
            xpath_value = "/" + xpath_value
        try:
            modal_text = await frame.evaluate(
                """({x, y, selector, xpath}) => {
                  const hit = document.elementFromPoint(x, y);
                  if (!hit) return null;
                  const modal = hit.closest(
                    '[role="dialog"], [aria-modal="true"],'
                    + ' .modal-outer-container, .modal,'
                    + ' [class*="modal"], [class*="dialog"],'
                    + ' [class*="overlay"]'
                  );
                  if (!modal) return null;
                  let target = null;
                  if (xpath) {
                    try {
                      target = document.evaluate(
                        xpath,
                        document,
                        null,
                        XPathResult.FIRST_ORDERED_NODE_TYPE,
                        null
                      ).singleNodeValue;
                    } catch (error) {
                      target = null;
                    }
                  } else if (selector) {
                    target = document.querySelector(selector);
                  }
                  if (!target) return null;
                  if (target === hit || target.contains(hit)) {
                    return null;
                  }
                  return (
                    modal.innerText
                    || modal.getAttribute('aria-label')
                    || 'dialog'
                  ).slice(0, 80);
                }""",
                {
                    "x": point_x,
                    "y": point_y,
                    "selector": element.css_path,
                    "xpath": xpath_value,
                },
            )
        except Exception:  # noqa: BLE001
            return
        if modal_text:
            raise ActionError(
                error_type=ErrorType.COVERED,
                message=(
                    f"目标 {element.ref} 被弹窗遮挡"
                    f"（{modal_text}），请操作弹窗内元素"
                ),
            )

    async def is_visible(self, element: ElementDescriptor) -> bool:
        """检查元素是否可见。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            return False
        with self._action_guard(
            action_name="可见性检查",
            element=element,
        ):
            return await resolved.locator.is_visible()

    async def is_checked(self, element: ElementDescriptor) -> bool:
        """检查元素是否被勾选。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="勾选检查", element=element):
            if await self._is_native_checkable(resolved.locator):
                return await resolved.locator.is_checked()
            state = await self._read_checked_state(resolved.locator)
            if state is not None:
                return state
            return bool(element.checked)

    async def is_enabled(self, element: ElementDescriptor) -> bool:
        """检查元素是否可用。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法定位",
            )
        with self._action_guard(action_name="可用性检查", element=element):
            return await resolved.locator.is_enabled()

    async def screenshot(
        self,
        *,
        path: Path,
        full_page: bool = False,
    ) -> Path:
        """截图并保存。"""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._action_guard(action_name="截图"):
            await self.page.screenshot(
                path=str(path),
                full_page=full_page,
            )
        return path

    async def eval_js(
        self,
        *,
        script: str,
        element: ElementDescriptor | None = None,
    ) -> str:
        """执行 JS，默认关闭。"""
        if not settings.ALLOW_EVAL_JS:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message="eval_js 未启用，请设置 ALLOW_EVAL_JS=true",
            )
        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法定位",
                )
            result = await resolved.locator.evaluate(script)
        else:
            result = await self.page.evaluate(script)
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False)

    async def select(
        self,
        element: ElementDescriptor,
        value: str | None = None,
        *,
        by: str = "value",
        label: str | None = None,
        index: int | None = None,
    ) -> None:
        """选择下拉选项，支持 value/label/index。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标选择下拉项",
            )
        if by == "value":
            if value is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="select 缺少 value",
                )
            option = {"value": value}
        elif by == "label":
            if label is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="select 缺少 label",
                )
            option = {"label": label}
        else:
            if index is None:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message="select 缺少 index",
                )
            option = {"index": index}
        with self._action_guard(action_name="选择下拉项", element=element):
            await resolved.locator.select_option(
                **option,
                timeout=self._action_timeout_ms,
            )

    async def check(self, element: ElementDescriptor, *, checked: bool) -> None:
        """勾选或取消勾选。

        原生 ``input[type=checkbox|radio]`` 使用 ``set_checked``；
        自绘控件（span/div + 类名，例如 ``icon-select``）不支持
        ``set_checked``，改为先读取选中状态，需要切换时点击一次。
        """
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标勾选",
            )
        locator = resolved.locator
        try:
            is_native = await self._is_native_checkable(locator)
            if is_native:
                await locator.set_checked(
                    checked,
                    timeout=self._action_timeout_ms,
                )
            else:
                current = await self._read_checked_state(locator)
                if current is None or current != checked:
                    await locator.click(
                        timeout=self._action_timeout_ms,
                    )
        except PlaywrightTimeoutError as error:
            raise ActionError(
                error_type=ErrorType.TIMEOUT,
                message=f"勾选元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"勾选元素 {element.ref} 失败：{error}",
            ) from error

    @staticmethod
    async def _is_native_checkable(locator: Any) -> bool:
        """判断定位器是否指向原生复选框/单选框。"""
        try:
            return bool(
                await locator.evaluate(
                    """el => el.tagName.toLowerCase() === 'input'
                      && ['checkbox', 'radio'].includes(
                        (el.type || '').toLowerCase())"""
                )
            )
        except Exception:  # noqa: BLE001
            return False

    @staticmethod
    async def _read_checked_state(locator: Any) -> bool | None:
        """读取自绘控件的选中状态；无法判断时返回 None。"""
        try:
            return await locator.evaluate(
                """el => {
                  const aria = el.getAttribute('aria-checked');
                  if (aria === 'true') return true;
                  if (aria === 'false') return false;
                  if (el.tagName.toLowerCase() === 'input') {
                    return Boolean(el.checked);
                  }
                  const role = (el.getAttribute('role') || '').toLowerCase();
                  const marker = String(el.className || '').toLowerCase();
                  const checkedPattern = /(^|[\\s_-])(checked|selected|active|is-agree)([\\s_-]|$)/;
                  if (checkedPattern.test(marker)) {
                    return true;
                  }
                  const controlPattern = /(checkbox|check-box|icon-select|icon-radio|switch)/;
                  const isControl = ['checkbox', 'radio', 'switch']
                    .includes(role)
                    || controlPattern.test(marker);
                  return isControl ? false : null;
                }"""
            )
        except Exception:  # noqa: BLE001
            return None

    async def hover(self, element: ElementDescriptor) -> None:
        """悬停元素。"""
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标悬停",
            )
        try:
            await resolved.locator.hover(
                timeout=self._action_timeout_ms,
            )
        except PlaywrightTimeoutError as error:
            raise ActionError(
                error_type=ErrorType.TIMEOUT,
                message=f"悬停元素 {element.ref} 超时：{element.name}",
            ) from error
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"悬停元素 {element.ref} 失败：{error}",
            ) from error

    async def press_key(
        self,
        key: str,
        *,
        element: ElementDescriptor | None = None,
        wait_feedback: bool = True,
    ) -> None:
        """按下键盘按键。"""
        if element is None:
            before_url = self.current_url
            try:
                await self.page.keyboard.press(key)
            except PlaywrightError as error:
                raise ActionError(
                    error_type=ErrorType.UNKNOWN,
                    message=f"按键 {key} 失败：{error}",
                ) from error
            if wait_feedback and key.lower() == "enter":
                await self.wait_for_feedback(
                    before_url=before_url,
                    timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
                )
            return
        resolved = await self._resolve(element)
        if resolved.locator is None:
            raise ActionError(
                error_type=ErrorType.NOT_FOUND,
                message=f"元素 {element.ref} 无法使用坐标聚焦按键",
            )
        before_url = self.current_url
        try:
            await resolved.locator.press(
                key,
                timeout=self._action_timeout_ms,
            )
        except PlaywrightError as error:
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"元素 {element.ref} 按键 {key} 失败：{error}",
            ) from error
        if wait_feedback and key.lower() == "enter":
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS,
            )

    async def scroll(
        self,
        direction: str = "down",
        *,
        element: ElementDescriptor | None = None,
        to: str | None = None,
        delta_x: int = 0,
        delta_y: int = 0,
    ) -> None:
        """滚动页面或容器。

        :param to: ``top`` / ``bottom`` / ``element``；``element`` 表示滚动到元素可见。
        """
        if to in ("top", "bottom"):
            if element is not None:
                resolved = await self._resolve(element)
                if resolved.locator is None:
                    raise ActionError(
                        error_type=ErrorType.NOT_FOUND,
                        message=f"元素 {element.ref} 无法定位",
                    )
                with self._action_guard(
                    action_name="滚动容器",
                    element=element,
                ):
                    await resolved.locator.evaluate(
                        """(el, t) => {
                          const max = Math.max(
                            0,
                            el.scrollHeight - el.clientHeight
                          );
                          el.scrollTo(0, t === 'top' ? 0 : max);
                        }""",
                        to,
                    )
                return
            with self._action_guard(action_name="滚动页面"):
                await self.page.evaluate(
                    """(t) => {
                      const isVisible = (el) => {
                        const style = window.getComputedStyle(el);
                        if (
                          style.display === 'none'
                          || style.visibility === 'hidden'
                        ) {
                          return false;
                        }
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                      };
                      const isScrollable = (el) => {
                        if (!isVisible(el)) return false;
                        if (
                          el.scrollHeight <= el.clientHeight + 1
                          && el.scrollWidth <= el.clientWidth + 1
                        ) {
                          return false;
                        }
                        const style = window.getComputedStyle(el);
                        const overflowY = style.overflowY;
                        const overflowX = style.overflowX;
                        const canY = (
                          overflowY === 'auto'
                          || overflowY === 'scroll'
                          || overflowY === 'overlay'
                          || overflowY === 'hidden'
                        ) && el.scrollHeight > el.clientHeight + 1;
                        const canX = (
                          overflowX === 'auto'
                          || overflowX === 'scroll'
                          || overflowX === 'overlay'
                          || overflowX === 'hidden'
                        ) && el.scrollWidth > el.clientWidth + 1;
                        return canY || canX;
                      };
                      const scrollToEdge = (target) => {
                        const maxY = Math.max(
                          0,
                          target.scrollHeight - target.clientHeight
                        );
                        target.scrollTo(0, t === 'top' ? 0 : maxY);
                      };
                      const doc = document.scrollingElement
                        || document.documentElement;
                      const docScrollable = Boolean(
                        doc && doc.scrollHeight > doc.clientHeight + 1
                      );
                      const candidates = Array.from(
                        document.querySelectorAll('*')
                      ).filter(
                        (el) => (
                          el !== document.documentElement
                          && el !== document.body
                          && isScrollable(el)
                        )
                      );
                      candidates.sort((a, b) => (
                        (b.clientWidth * b.clientHeight)
                        - (a.clientWidth * a.clientHeight)
                      ));
                      if (candidates.length > 0) {
                        scrollToEdge(candidates[0]);
                      }
                      if (docScrollable || candidates.length === 0) {
                        if (doc) {
                          window.scrollTo(0, t === 'top' ? 0 : doc.scrollHeight);
                        }
                      }
                    }""",
                    to,
                )
            return

        if element is not None:
            resolved = await self._resolve(element)
            if resolved.locator is None:
                raise ActionError(
                    error_type=ErrorType.NOT_FOUND,
                    message=f"元素 {element.ref} 无法使用坐标滚动",
                )
            if (
                to == "element"
                or (to is None and delta_x == 0 and delta_y == 0)
            ):
                with self._action_guard(
                    action_name="滚动到元素",
                    element=element,
                ):
                    await resolved.locator.scroll_into_view_if_needed()
                return
            scroll_x = delta_x or (
                _SCROLL_STEP if direction == "right"
                else -_SCROLL_STEP if direction == "left"
                else 0
            )
            scroll_y = delta_y or (
                _SCROLL_STEP if direction == "down"
                else -_SCROLL_STEP if direction == "up"
                else 0
            )
            with self._action_guard(
                action_name="滚动容器",
                element=element,
            ):
                await resolved.locator.evaluate(
                    "(el, d) => el.scrollBy(d.x, d.y)",
                    {"x": scroll_x, "y": scroll_y},
                )
            return

        horizontal = delta_x or (
            _SCROLL_STEP if direction == "right"
            else -_SCROLL_STEP if direction == "left"
            else 0
        )
        vertical = delta_y or (
            _SCROLL_STEP if direction == "down"
            else -_SCROLL_STEP if direction == "up"
            else 0
        )
        with self._action_guard(action_name="滚动页面"):
            await self.page.mouse.wheel(horizontal, vertical)

    async def click_xy(
        self,
        x: float,
        y: float,
        *,
        wait_feedback: bool = False,
    ) -> None:
        """按绝对坐标点击。"""
        viewport = self.page.viewport_size or {
            "width": self._viewport_width,
            "height": self._viewport_height,
        }
        if not (
            0 <= x < viewport["width"]
            and 0 <= y < viewport["height"]
        ):
            raise ActionError(
                error_type=ErrorType.UNKNOWN,
                message=f"坐标越界：({x}, {y})",
            )
        before_url = self.current_url
        before_signature = (
            await self._quick_dom_signature()
            if wait_feedback
            else None
        )
        await self.page.mouse.click(x, y)
        if wait_feedback:
            await self.wait_for_feedback(
                before_url=before_url,
                timeout_ms=settings.ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS,
                early_exit_on_dom_change=True,
                before_signature=before_signature,
            )

    async def capture_vision_image(self) -> str:
        """截取当前页面 JPEG 并返回 base64。"""
        with self._action_guard(action_name="视觉截图"):
            image_bytes = await self.page.screenshot(
                type="jpeg",
                quality=80,
            )
        return base64.b64encode(image_bytes).decode("utf-8")

    async def start_trace(self) -> None:
        """按配置开始 Playwright 原生 trace 录制。

        - ``full``：DOM 快照 + 截图 + 源码，回放信息最全但开销大
        - ``actions``（默认）：只记录动作时间线，开销可忽略
        - ``off``：不录制
        """
        if self._context is None:
            raise RuntimeError("浏览器尚未启动，无法开始 trace")
        mode = settings.ARTEMIS_WEB_TRACE_MODE
        if mode == "off":
            self._is_tracing = False
            return
        if self._trace_dir is not None:
            self._trace_dir.mkdir(parents=True, exist_ok=True)
        is_full = mode == "full"
        await self.context.tracing.start(
            screenshots=is_full,
            snapshots=is_full,
            sources=is_full,
        )
        self._is_tracing = True

    async def stop_trace(self) -> None:
        """停止 trace 并保存 trace.zip。"""
        if not self._is_tracing:
            return
        trace_path = None
        if self._trace_dir is not None:
            trace_path = self._trace_dir / "trace.zip"
        await self.context.tracing.stop(path=str(trace_path) if trace_path else None)
        self._is_tracing = False
