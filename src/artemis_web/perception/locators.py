"""多级元素定位解析。

优先级：test_id → role 精确 → role 模糊 → label → placeholder → text → css。
解析在元素所属 frame 内进行；多命中时先按可见性过滤，再用该元素的
唯一 CSS 路径消歧，仍无法唯一确定才报歧义。
"""

from dataclasses import dataclass
from typing import Callable

from playwright.async_api import Frame, Locator, Page

from artemis_web.constants import ErrorType
from artemis_web.drivers.types import ActionError, BBox, ElementDescriptor


@dataclass(slots=True)
class ResolvedLocator:
    """定位结果。坐标兜底时 ``locator`` 为 None。"""

    locator: Locator | None
    strategy: str
    count: int
    bbox: BBox | None = None
    frame_index: int = 0


class LocatorResolver:
    """按固定优先级解析元素定位器。"""

    def __init__(self, page: Page) -> None:
        self._page = page

    def _frame(self, element: ElementDescriptor) -> Frame:
        frames = self._page.frames
        if 0 <= element.frame_index < len(frames):
            return frames[element.frame_index]
        return self._page.main_frame

    def _candidates(
        self,
        element: ElementDescriptor,
        frame: Frame,
    ) -> list[tuple[str, Locator]]:
        specs: list[tuple[str, Callable[[], Locator]]] = []
        if element.test_id:
            specs.append(
                ("test_id", lambda: frame.get_by_test_id(element.test_id))
            )
        if element.role and element.name:
            specs.append(
                (
                    "role_exact",
                    lambda: frame.get_by_role(
                        element.role,
                        name=element.name,
                        exact=True,
                    ),
                )
            )
            specs.append(
                (
                    "role_partial",
                    lambda: frame.get_by_role(
                        element.role,
                        name=element.name,
                        exact=False,
                    ),
                )
            )
        if element.label:
            specs.append(
                ("label", lambda: frame.get_by_label(element.label, exact=True))
            )
        if element.placeholder:
            specs.append(
                (
                    "placeholder",
                    lambda: frame.get_by_placeholder(
                        element.placeholder,
                        exact=True,
                    ),
                )
            )
        text_value = element.text or element.name
        if text_value:
            specs.append(
                ("text", lambda: frame.get_by_text(text_value, exact=True))
            )
        if element.css_path:
            specs.append(("css", lambda: frame.locator(element.css_path)))
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            specs.append(
                (
                    "xpath",
                    lambda value=xpath_value: frame.locator(
                        f"xpath={value}"
                    ),
                )
            )

        candidates: list[tuple[str, Locator]] = []
        for strategy, factory in specs:
            try:
                candidates.append((strategy, factory()))
            except Exception:  # noqa: BLE001
                continue
        return candidates

    async def resolve(
        self,
        element: ElementDescriptor,
        *,
        allow_coordinate: bool = False,
    ) -> ResolvedLocator:
        """解析元素的唯一定位器。

        :param element: 元素描述符。
        :param allow_coordinate: 是否允许退回坐标点击。
        :return: 定位结果。
        :raises ActionError: 未找到、不可见或存在歧义时。
        """
        frame = self._frame(element)
        last_error: ErrorType | None = None
        for strategy, locator in self._candidates(element, frame):
            try:
                count = await locator.count()
            except Exception:  # noqa: BLE001
                continue
            if count > 1:
                visible_indexes = await self._visible_indexes(
                    locator,
                    count,
                )
                if len(visible_indexes) == 1:
                    return ResolvedLocator(
                        locator=locator.nth(visible_indexes[0]),
                        strategy=f"{strategy}_visible",
                        count=1,
                        frame_index=element.frame_index,
                    )
                disambiguated = await self._disambiguate(
                    element=element,
                    frame=frame,
                )
                if disambiguated is not None:
                    return disambiguated
                raise ActionError(
                    error_type=ErrorType.AMBIGUOUS,
                    message=(
                        f"元素 {element.ref}（{element.role} {element.name}）"
                        f"在 {strategy} 定位下命中 {count} 个，且无法消歧"
                    ),
                    suggestions=await self._suggestions(frame, element),
                )
            if count == 0:
                continue
            try:
                is_visible = await locator.first.is_visible()
            except Exception:  # noqa: BLE001
                continue
            if not is_visible:
                last_error = ErrorType.NOT_VISIBLE
                continue
            return ResolvedLocator(
                locator=locator.first,
                strategy=strategy,
                count=1,
                frame_index=element.frame_index,
            )

        if allow_coordinate and element.bbox is not None:
            return ResolvedLocator(
                locator=None,
                strategy="coordinate",
                count=1,
                bbox=element.bbox,
                frame_index=element.frame_index,
            )

        raise ActionError(
            error_type=last_error or ErrorType.NOT_FOUND,
            message=(
                f"无法定位元素 {element.ref}（{element.role} {element.name}），"
                "已尝试全部定位策略"
            ),
            suggestions=await self._suggestions(frame, element),
        )

    @staticmethod
    async def _visible_indexes(
        locator: Locator,
        count: int,
    ) -> list[int]:
        """返回多命中中可见元素的序号。"""
        indexes: list[int] = []
        for index in range(count):
            try:
                if await locator.nth(index).is_visible():
                    indexes.append(index)
            except Exception:  # noqa: BLE001
                continue
        return indexes

    async def _disambiguate(
        self,
        *,
        element: ElementDescriptor,
        frame: Frame,
    ) -> ResolvedLocator | None:
        """用描述符记录的唯一 CSS 路径消歧，并校验名称一致。"""
        if element.css_path:
            selector_locator = frame.locator(element.css_path)
        elif element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            selector_locator = frame.locator(f"xpath={xpath_value}")
        else:
            return None
        try:
            if await selector_locator.count() != 1:
                return None
            if not await selector_locator.first.is_visible():
                return None
            if not await self._matches_name(
                selector_locator.first,
                element,
            ):
                return None
        except Exception:  # noqa: BLE001
            return None
        return ResolvedLocator(
            locator=selector_locator.first,
            strategy="css_disambiguated",
            count=1,
            frame_index=element.frame_index,
        )

    @staticmethod
    async def _matches_name(
        locator: Locator,
        element: ElementDescriptor,
    ) -> bool:
        if not element.name:
            return True
        try:
            text = (await locator.inner_text()).strip()
        except Exception:  # noqa: BLE001
            text = ""
        try:
            aria_label = (await locator.get_attribute("aria-label")) or ""
        except Exception:  # noqa: BLE001
            aria_label = ""
        try:
            placeholder = (await locator.get_attribute("placeholder")) or ""
        except Exception:  # noqa: BLE001
            placeholder = ""
        actual = (
            aria_label.strip()
            or text.strip()
            or placeholder.strip()
        )
        return bool(actual) and (
            actual == element.name or element.name in actual
        )

    async def _suggestions(
        self,
        frame: Frame,
        element: ElementDescriptor,
    ) -> list[str]:
        """返回页面中名称相似的候选元素文本。"""
        if not element.name:
            return []
        try:
            texts = await frame.get_by_text(
                element.name,
                exact=False,
            ).all_inner_texts()
        except Exception:  # noqa: BLE001
            return []
        suggestions: list[str] = []
        for text in texts:
            cleaned = " ".join(text.split())
            if cleaned and cleaned != element.name and cleaned not in suggestions:
                suggestions.append(cleaned)
        return suggestions[:3]
