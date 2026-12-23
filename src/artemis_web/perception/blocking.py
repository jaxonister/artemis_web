"""反爬与安全验证页面识别。

只匹配明确的验证页标记，避免把普通登录页、验证码输入页
误判为不可继续。识别结果用于快速失败，而不是让模型反复重试。
"""

from dataclasses import dataclass

from artemis_web.config.constants import (
    BLOCK_PAGE_COMBINED_MARKERS,
    BLOCK_PAGE_TEXT_MARKERS,
)
from artemis_web.drivers.types import PageSnapshot


@dataclass(frozen=True, slots=True)
class BlockPageInfo:
    """命中反爬页面时的描述。"""

    label: str
    marker: str


def detect_block_page(
    *,
    title: str,
    url: str,
    text: str,
) -> BlockPageInfo | None:
    """识别页面是否属于明确的反爬/安全验证页。

    :param title: 页面标题。
    :param url: 当前页面 URL。
    :param text: 页面可见文本（包含元素名称、提示与正文摘要）。
    :return: 命中信息；未命中返回 None。
    """
    haystack = "\n".join(part for part in (title, url, text) if part)
    lowered = haystack.lower()
    for marker, label in BLOCK_PAGE_TEXT_MARKERS:
        if marker.lower() in lowered:
            return BlockPageInfo(label=label, marker=marker)
    for markers, label in BLOCK_PAGE_COMBINED_MARKERS:
        if all(marker.lower() in lowered for marker in markers):
            return BlockPageInfo(
                label=label,
                marker=" + ".join(markers),
            )
    return None


def snapshot_text(snapshot: PageSnapshot, *, limit: int = 8000) -> str:
    """从快照中拼接用于识别的文本。

    :param snapshot: 页面快照。
    :param limit: 最大字符数，避免超长页面拖慢识别。
    :return: 标题、元素文本、提示拼接后的文本。
    """
    parts: list[str] = [snapshot.title]
    for element in snapshot.elements:
        parts.extend(
            (
                element.name,
                element.text,
                element.placeholder,
                element.value,
            )
        )
    for alert in snapshot.alerts:
        parts.append(alert.text)
    return "\n".join(part for part in parts if part)[:limit]
