"""多级元素定位解析。

当描述符带有快照记录的 css_path/xpath 时，优先尝试该路径：唯一命中且节点
类型、名称与快照身份一致、可见且可用时直接使用，解决多个同名按钮下
text/role 多命中无法消歧的问题；路径失效、节点变化或不唯一时继续原有策略。
原有优先级：test_id → role 精确 → role 模糊 → label → placeholder → text → css → xpath。
解析在元素所属 frame 内进行；多命中时先按可见性过滤，再用该元素的
唯一 CSS/XPath 路径消歧（校验 tag/type 与名称）；描述符带 CSS/XPath 时，
任何策略唯一命中的候选节点都必须与快照路径指向同一 DOM 节点，不一致则
丢弃并继续尝试后续策略；消歧失败时记录歧义并继续尝试后续策略，全部策略
均无法唯一定位才报歧义。
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Callable

from playwright.async_api import Frame, Locator, Page

from artemis_web.constants import ErrorType
from artemis_web.drivers.types import ActionError, BBox, ElementDescriptor

_READ_NAMES_JS = r"""
(el) => {
  const normalize = (value) =>
    String(value || "").replace(/\s+/g, " ").trim();
  const names = [];
  const push = (value) => {
    const cleaned = normalize(value);
    if (cleaned) names.push(cleaned);
  };
  try {
    if (el.labels && el.labels.length) {
      for (const label of el.labels) {
        push(label.innerText || label.textContent);
      }
    }
  } catch (error) {}
  try {
    if (el.id) {
      const label = document.querySelector(
        `label[for="${CSS.escape(el.id)}"]`
      );
      if (label) push(label.innerText || label.textContent);
    }
  } catch (error) {}
  try {
    const parentLabel = el.closest ? el.closest("label") : null;
    if (parentLabel) {
      push(parentLabel.innerText || parentLabel.textContent);
    }
  } catch (error) {}
  try {
    const labelledBy = el.getAttribute
      ? el.getAttribute("aria-labelledby")
      : "";
    if (labelledBy) {
      const parts = labelledBy
        .split(/\s+/)
        .map((id) => {
          const node = document.getElementById(id);
          return node
            ? normalize(node.innerText || node.textContent)
            : "";
        })
        .filter(Boolean);
      if (parts.length) push(parts.join(" "));
    }
  } catch (error) {}
  try {
    push(el.getAttribute ? el.getAttribute("aria-label") : "");
    push(el.getAttribute ? el.getAttribute("placeholder") : "");
    push(el.getAttribute ? el.getAttribute("title") : "");
  } catch (error) {}
  try {
    const tag = (el.tagName || "").toLowerCase();
    if (!["input", "textarea", "select"].includes(tag)) {
      push(el.innerText || el.textContent);
    }
  } catch (error) {}
  return names;
}
"""

_CONTROL_SIGNATURE_JS = r"""
(el) => {
  const tag = (el.tagName || "").toLowerCase();
  let type = "";
  try {
    if (el.type !== undefined && el.type !== null) {
      type = String(el.type);
    } else if (el.getAttribute) {
      type = String(el.getAttribute("type") || "");
    }
  } catch (error) {
    type = "";
  }
  return {tag, type: type.toLowerCase()};
}
"""

_SNAPSHOT_IDENTITY_JS = r"""
(el, references) => {
  const doc = el.ownerDocument;
  if (!doc) return false;
  for (const reference of references || []) {
    try {
      if (reference.kind === "css") {
        const node = doc.querySelector(reference.value);
        if (node && node === el) return true;
      } else if (reference.kind === "xpath") {
        const node = doc.evaluate(
          reference.value,
          doc,
          null,
          XPathResult.FIRST_ORDERED_NODE_TYPE,
          null
        ).singleNodeValue;
        if (node && node === el) return true;
      }
    } catch (error) {}
  }
  return false;
}
"""


def _normalize_label(value: str) -> str:
    """折叠空白并去除首尾空格。"""
    return " ".join(str(value or "").split())


def _name_matches(expected: str, actual_names: Sequence[str]) -> bool:
    """判断描述符名称是否与任一页面名称匹配。"""
    expected_clean = _normalize_label(expected)
    if not expected_clean:
        return True
    for raw in actual_names:
        actual = _normalize_label(raw)
        if not actual:
            continue
        if actual == expected_clean or expected_clean in actual:
            return True
    return False


def _matches_descriptor_name(
    expected: str,
    actual_names: Sequence[str],
    descriptor_label: str = "",
) -> bool:
    """按页面名称或描述符 label 回退校验名称。

    页面能读取到名称时以页面为准；页面完全读不到名称时使用描述符
    记录的 label 校验；两者都为空则视为壳结构匹配。
    """
    if not _normalize_label(expected):
        return True
    cleaned = [
        cleaned_name
        for raw in actual_names
        if (cleaned_name := _normalize_label(raw))
    ]
    if cleaned:
        return _name_matches(expected, cleaned)
    descriptor_label_clean = _normalize_label(descriptor_label)
    if descriptor_label_clean:
        return _name_matches(expected, [descriptor_label_clean])
    return True


def _control_signature_matches(
    element: ElementDescriptor,
    signature: Mapping[str, str],
) -> bool:
    """校验页面元素 tag 与 type 是否与描述符一致。"""
    actual_tag = _normalize_label(str(signature.get("tag") or "")).lower()
    actual_type = _normalize_label(str(signature.get("type") or "")).lower()
    expected_tag = _normalize_label(element.tag).lower()
    expected_type = _normalize_label(element.type).lower()
    if expected_tag and expected_tag != actual_tag:
        return False
    if expected_type and expected_type != actual_type:
        if not (
            actual_tag == "select"
            and expected_type == "select"
            and actual_type.startswith("select")
        ):
            return False
    return True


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
        preferred = await self._resolve_by_snapshot_path(element, frame)
        if preferred is not None:
            return preferred
        last_error: ErrorType | None = None
        ambiguities: list[tuple[str, int]] = []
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
                    target = locator.nth(visible_indexes[0])
                    if (
                        (
                            strategy not in {"css", "xpath"}
                            or await self._matches_control_signature(
                                target,
                                element,
                            )
                        )
                        and await self._matches_snapshot_identity(
                            target,
                            element,
                            frame,
                        )
                    ):
                        return ResolvedLocator(
                            locator=target,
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
                ambiguities.append((strategy, count))
                continue
            if count == 0:
                continue
            if strategy in {"css", "xpath"} and not (
                await self._matches_control_signature(
                    locator.first,
                    element,
                )
            ):
                continue
            try:
                is_visible = await locator.first.is_visible()
            except Exception:  # noqa: BLE001
                continue
            if not is_visible:
                last_error = ErrorType.NOT_VISIBLE
                continue
            if not await self._matches_snapshot_identity(
                locator.first,
                element,
                frame,
            ):
                continue
            return ResolvedLocator(
                locator=locator.first,
                strategy=strategy,
                count=1,
                frame_index=element.frame_index,
            )

        if ambiguities:
            details = "、".join(
                f"{strategy} 命中 {count} 个"
                for strategy, count in ambiguities
            )
            raise ActionError(
                error_type=ErrorType.AMBIGUOUS,
                message=(
                    f"元素 {element.ref}（{element.role} {element.name}）"
                    f"无法唯一定位：{details}，且全部策略均无法唯一消歧"
                ),
                suggestions=await self._suggestions(frame, element),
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

    async def _resolve_by_snapshot_path(
        self,
        element: ElementDescriptor,
        frame: Frame,
    ) -> ResolvedLocator | None:
        """优先用快照记录的 css_path/xpath 定位唯一且身份一致的元素。

        路径唯一命中后校验节点类型、名称、快照身份、可见与可用；任一条件
        不满足则返回 None，由原有定位策略继续处理并给出原有错误。
        """
        selectors: list[tuple[str, str]] = []
        if element.css_path:
            selectors.append(("css_disambiguated", element.css_path))
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            selectors.append(("xpath", f"xpath={xpath_value}"))
        if not selectors:
            return None
        for strategy, selector in selectors:
            try:
                path_locator = frame.locator(selector)
                if await path_locator.count() != 1:
                    continue
                target = path_locator.first
                if not await self._matches_control_signature(target, element):
                    continue
                if element.test_id:
                    actual_test_id = (
                        await target.get_attribute("data-testid") or ""
                    )
                    if actual_test_id != element.test_id:
                        continue
                if element.placeholder:
                    actual_placeholder = (
                        await target.get_attribute("placeholder") or ""
                    )
                    if actual_placeholder != element.placeholder:
                        continue
                if not await self._matches_name(target, element):
                    continue
                if not await self._matches_snapshot_identity(
                    target,
                    element,
                    frame,
                ):
                    continue
                if not await target.is_visible():
                    continue
                if not await target.is_enabled():
                    continue
            except Exception:  # noqa: BLE001
                continue
            semantic_strategy = await self._unique_semantic_strategy(
                element,
                frame,
                target,
            )
            return ResolvedLocator(
                locator=target,
                strategy=semantic_strategy or strategy,
                count=1,
                frame_index=element.frame_index,
            )
        return None

    async def _unique_semantic_strategy(
        self,
        element: ElementDescriptor,
        frame: Frame,
        target: Locator,
    ) -> str:
        """若原有语义策略唯一命中同一节点，则返回该语义策略名。

        这样 trace/代码生成仍可优先使用语义定位；同名多命中时保持快照路径
        策略（如 ``css_disambiguated``）以生成精确路径代码。
        """
        for strategy, locator in self._candidates(element, frame):
            if strategy in {"css", "xpath"}:
                continue
            try:
                if await locator.count() != 1:
                    continue
                candidate = locator.first
                if not await candidate.is_visible():
                    continue
                if not await self._same_node(candidate, target):
                    continue
            except Exception:  # noqa: BLE001
                continue
            return strategy
        return ""

    @staticmethod
    async def _same_node(left: Locator, right: Locator) -> bool:
        """判断两个定位器是否指向同一个 DOM 节点。"""
        left_handle = None
        right_handle = None
        try:
            left_handle = await left.element_handle()
            right_handle = await right.element_handle()
            if left_handle is None or right_handle is None:
                return False
            return bool(
                await left_handle.evaluate(
                    "(el, other) => el === other",
                    right_handle,
                )
            )
        except Exception:  # noqa: BLE001
            return False
        finally:
            for handle in (left_handle, right_handle):
                if handle is not None:
                    try:
                        await handle.dispose()
                    except Exception:  # noqa: BLE001
                        pass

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
        """用描述符记录的唯一 CSS/XPath 路径消歧，并校验 tag/type 与名称。"""
        selectors: list[str] = []
        if element.css_path:
            selectors.append(element.css_path)
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            selectors.append(f"xpath={xpath_value}")
        for selector in selectors:
            selector_locator = frame.locator(selector)
            try:
                if await selector_locator.count() != 1:
                    continue
                target = selector_locator.first
                if not await target.is_visible():
                    continue
                if not await self._matches_control_signature(
                    target,
                    element,
                ):
                    continue
                if not await self._matches_name(target, element):
                    continue
            except Exception:  # noqa: BLE001
                continue
            return ResolvedLocator(
                locator=target,
                strategy="css_disambiguated",
                count=1,
                frame_index=element.frame_index,
            )
        return None

    @staticmethod
    async def _matches_snapshot_identity(
        locator: Locator,
        element: ElementDescriptor,
        frame: Frame,
    ) -> bool:
        """校验候选节点与描述符快照中的 css_path/xpath 指向同一节点。

        描述符没有 css_path/xpath 时保持原有行为；否则仅在候选已唯一确定时
        执行节点身份对比，避免对多命中候选逐个检查带来额外开销。
        """
        references: list[dict[str, str]] = []
        if element.css_path:
            references.append(
                {"kind": "css", "value": element.css_path}
            )
        if element.xpath:
            xpath_value = element.xpath
            if not xpath_value.startswith(("/", "(", ".")):
                xpath_value = "/" + xpath_value
            references.append(
                {"kind": "xpath", "value": xpath_value}
            )
        if not references:
            return True
        try:
            if await locator.evaluate(
                _SNAPSHOT_IDENTITY_JS,
                references,
            ):
                return True
        except Exception:  # noqa: BLE001
            pass
        return await LocatorResolver._matches_identity_by_locator(
            locator=locator,
            references=references,
            frame=frame,
        )

    @staticmethod
    async def _matches_identity_by_locator(
        *,
        locator: Locator,
        references: Sequence[Mapping[str, str]],
        frame: Frame,
    ) -> bool:
        """在候选所属 frame 内用 Playwright 选择器语义比较节点身份。

        兼容 Shadow DOM 等 ``document.querySelector`` 无法直接穿透的场景。
        """
        try:
            target_handle = await locator.element_handle()
        except Exception:  # noqa: BLE001
            return False
        if target_handle is None:
            return False
        try:
            for reference in references:
                kind = str(reference.get("kind") or "")
                value = str(reference.get("value") or "")
                selector = (
                    value if kind == "css" else f"xpath={value}"
                )
                try:
                    reference_locator = frame.locator(selector)
                    if await reference_locator.count() != 1:
                        continue
                    reference_handle = (
                        await reference_locator.first.element_handle()
                    )
                    if reference_handle is None:
                        continue
                    try:
                        is_same = await target_handle.evaluate(
                            "(el, other) => el === other",
                            reference_handle,
                        )
                    finally:
                        await reference_handle.dispose()
                    if is_same:
                        return True
                except Exception:  # noqa: BLE001
                    continue
            return False
        finally:
            await target_handle.dispose()

    @staticmethod
    async def _matches_control_signature(
        locator: Locator,
        element: ElementDescriptor,
    ) -> bool:
        if not element.tag and not element.type:
            return True
        try:
            signature = await locator.evaluate(_CONTROL_SIGNATURE_JS)
        except Exception:  # noqa: BLE001
            return False
        if not isinstance(signature, dict):
            return False
        return _control_signature_matches(element, signature)

    @staticmethod
    async def _matches_name(
        locator: Locator,
        element: ElementDescriptor,
    ) -> bool:
        if not _normalize_label(element.name):
            return True
        try:
            raw_names = await locator.evaluate(_READ_NAMES_JS)
        except Exception:  # noqa: BLE001
            raw_names = []
        actual_names = (
            [str(name) for name in raw_names if name]
            if isinstance(raw_names, list)
            else []
        )
        return _matches_descriptor_name(
            element.name,
            actual_names,
            element.label,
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
