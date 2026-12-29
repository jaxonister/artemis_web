"""内置 DOM 元素提取器。

交互元素优先、文本元素其次；可见弹窗/对话框子树优先于背景页面。
"""

from pathlib import Path

from playwright.async_api import Page

from artemis_web.config.constants import (
    DEFAULT_MAX_INTERACTIVE_ELEMENTS,
    DEFAULT_MAX_TEXT_ELEMENTS,
    DEFAULT_MAX_TEXT_LENGTH,
)
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)

_EXTRACTOR_JS_PATH = Path(__file__).with_name("extractor_js.js")

_INTERACTIVE_TAGS = {
    "a",
    "button",
    "input",
    "select",
    "textarea",
    "summary",
    "canvas",
}
_INTERACTIVE_ROLES = {
    "button",
    "link",
    "checkbox",
    "radio",
    "tab",
    "menuitem",
    "option",
    "combobox",
    "textbox",
    "switch",
    "slider",
    "spinbutton",
}


def is_interactive_element(element: ElementDescriptor) -> bool:
    """判断元素是否属于交互类。"""
    return (
        element.tag in _INTERACTIVE_TAGS
        or element.role in _INTERACTIVE_ROLES
        or element.is_draggable
        or element.is_scrollable
    )


def _limit_elements(
    elements: list[ElementDescriptor],
    *,
    max_interactive: int,
    max_text: int,
) -> list[ElementDescriptor]:
    """按弹窗优先、交互优先的顺序应用全局配额。"""
    modal = [
        element
        for element in elements
        if element.container.startswith("dialog:")
    ]
    page = [
        element
        for element in elements
        if not element.container.startswith("dialog:")
    ]

    def _split(
        items: list[ElementDescriptor],
    ) -> tuple[list[ElementDescriptor], list[ElementDescriptor]]:
        interactive = [
            element for element in items if is_interactive_element(element)
        ]
        text = [
            element for element in items if not is_interactive_element(element)
        ]
        return interactive, text

    modal_interactive, modal_text = _split(modal)
    page_interactive, page_text = _split(page)

    selected_interactive = (
        modal_interactive + page_interactive
    )[:max_interactive]
    selected_text = (modal_text + page_text)[:max_text]
    return selected_interactive + selected_text


class DomExtractor:
    """遍历页面各 frame，提取可见元素。"""

    def __init__(
        self,
        *,
        max_interactive_elements: int = DEFAULT_MAX_INTERACTIVE_ELEMENTS,
        max_text_elements: int = DEFAULT_MAX_TEXT_ELEMENTS,
        max_text_length: int = DEFAULT_MAX_TEXT_LENGTH,
    ) -> None:
        self._max_interactive = max_interactive_elements
        self._max_text = max_text_elements
        self._max_text_length = max_text_length
        self._js_source = _EXTRACTOR_JS_PATH.read_text(encoding="utf-8")

    async def extract(self, page: Page) -> list[ElementDescriptor]:
        """提取当前页面元素。

        :param page: Playwright 页面对象。
        :return: 元素描述符列表（ref 尚未分配）。
        """
        options = {
            "maxInteractive": self._max_interactive,
            "maxText": self._max_text,
            "maxTextLength": self._max_text_length,
        }
        elements: list[ElementDescriptor] = []
        for frame_index, frame in enumerate(page.frames):
            try:
                raw_items = await frame.evaluate(
                    self._js_source,
                    options,
                )
            except Exception as error:  # noqa: BLE001
                logger.warning(
                    "提取 frame 失败，已跳过：frame_index={}, error={}",
                    frame_index,
                    error,
                )
                continue
            for raw_item in raw_items or []:
                elements.append(
                    ElementDescriptor(
                        ref="",
                        source_ref=f"i{len(elements) + 1}",
                        frame_index=frame_index,
                        **raw_item,
                    )
                )
        return _limit_elements(
            elements,
            max_interactive=self._max_interactive,
            max_text=self._max_text,
        )


def assign_refs(
    elements: list[ElementDescriptor],
    *,
    start: int = 1,
) -> list[ElementDescriptor]:
    """为元素列表分配公开 ref。

    :param elements: 元素描述符列表。
    :param start: 起始编号；驱动在多次快照间递增该值，保证旧 ref 不会复用。
    :return: 带有 e{start}..e{start+N-1} 编号的新列表。
    """
    return [
        element.model_copy(update={"ref": f"e{index}"})
        for index, element in enumerate(elements, start=start)
    ]
