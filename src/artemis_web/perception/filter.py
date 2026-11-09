"""自定义 JS 元素过滤器。

过滤器只负责从内置提取结果中挑选元素，不允许注入或篡改定位字段。
任何不合法输入都会以 FilterValidationError 精确失败。
"""

import asyncio
from typing import Any

from playwright.async_api import Page

from artemis_web.config.constants import DEFAULT_FILTER_TIMEOUT_MS
from artemis_web.drivers.types import ElementDescriptor

_ALLOWED_OVERRIDE_FIELDS = {"ref", "name", "text", "label", "placeholder"}


class FilterValidationError(Exception):
    """过滤器返回值不合法时抛出的异常。"""

    def __init__(self, *, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


class FilterConfigError(ValueError):
    """过滤器配置错误，例如文件不存在。"""


class ElementFilter:
    """执行用户提供的 JS 过滤函数。"""

    def __init__(
        self,
        *,
        js_source: str | None,
        timeout_ms: int = DEFAULT_FILTER_TIMEOUT_MS,
    ) -> None:
        self._js_source = js_source.strip() if js_source else None
        self._timeout_ms = timeout_ms

    @property
    def is_enabled(self) -> bool:
        """是否启用自定义过滤。"""
        return bool(self._js_source)

    async def apply(
        self,
        page: Page,
        elements: list[ElementDescriptor],
    ) -> list[ElementDescriptor]:
        """执行过滤并返回保留下来的元素。

        :param page: Playwright 页面对象，用于执行 JS。
        :param elements: 内置提取结果。
        :return: 过滤后的元素列表。
        :raises FilterValidationError: 返回值不合法时。
        """
        if not self.is_enabled or not elements:
            return elements

        payload = [
            {
                "ref": element.source_ref or element.ref,
                **element.model_dump(exclude={"ref", "source_ref"}),
            }
            for element in elements
        ]

        try:
            raw_result: Any = await asyncio.wait_for(
                page.evaluate(self._js_source, payload),
                timeout=self._timeout_ms / 1000,
            )
        except asyncio.TimeoutError as error:
            raise FilterValidationError(
                code="execution_failed",
                detail=f"过滤器执行超过 {self._timeout_ms}ms",
            ) from error
        except Exception as error:  # noqa: BLE001
            raise FilterValidationError(
                code="execution_failed",
                detail=str(error),
            ) from error

        if not isinstance(raw_result, list):
            raise FilterValidationError(
                code="return_not_array",
                detail=f"实际类型：{type(raw_result).__name__}",
            )
        if not raw_result:
            raise FilterValidationError(
                code="empty_result",
                detail="过滤器返回空数组",
            )

        by_source_ref = {
            element.source_ref or element.ref: element for element in elements
        }
        seen_refs: set[str] = set()
        filtered: list[ElementDescriptor] = []

        for index, item in enumerate(raw_result):
            if not isinstance(item, dict):
                raise FilterValidationError(
                    code="invalid_item",
                    detail=f"下标 {index} 不是对象",
                )
            ref = item.get("ref")
            if not isinstance(ref, str) or not ref:
                raise FilterValidationError(
                    code="invalid_item",
                    detail=f"下标 {index} 缺少 ref",
                )
            if ref not in by_source_ref:
                raise FilterValidationError(
                    code="unknown_ref",
                    detail=f"下标 {index} 的 ref={ref} 不在入参中",
                )
            if ref in seen_refs:
                raise FilterValidationError(
                    code="duplicate_ref",
                    detail=f"下标 {index} 的 ref={ref} 重复",
                )
            seen_refs.add(ref)

            for key in item:
                if key not in _ALLOWED_OVERRIDE_FIELDS:
                    raise FilterValidationError(
                        code="forbidden_field",
                        detail=f"下标 {index} 出现未授权字段 {key}",
                    )

            original = by_source_ref[ref]
            overrides = {key: value for key, value in item.items() if key != "ref"}
            filtered.append(original.model_copy(update=overrides))

        return filtered
