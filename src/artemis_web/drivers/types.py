"""驱动层数据模型。"""

import time
from typing import Literal

from pydantic import BaseModel, Field

from artemis_web.constants import ErrorType

__all__ = [
    "ActionError",
    "AlertDescriptor",
    "BBox",
    "ElementDescriptor",
    "ErrorType",
    "PageSnapshot",
]


class BBox(BaseModel):
    """元素在页面中的包围盒。"""

    x: float
    y: float
    width: float
    height: float


class AlertDescriptor(BaseModel):
    """页面可见提示/告警。"""

    text: str
    level: Literal["error", "warning", "info", "success"] = "info"
    selector: str = ""
    frame_index: int = 0


class ElementDescriptor(BaseModel):
    """页面元素描述符。

    ``ref`` 是当前快照内的元素编号；``source_ref`` 是过滤前的内部临时编号。
    """

    ref: str
    source_ref: str = ""
    role: str = ""
    name: str = ""
    tag: str = ""
    type: str = ""
    label: str = ""
    placeholder: str = ""
    text: str = ""
    test_id: str = ""
    href: str = ""
    value: str = ""
    checked: bool = False
    is_enabled: bool = True
    is_visible: bool = True
    is_draggable: bool = False
    frame_index: int = 0
    css_path: str = ""
    xpath: str = ""
    bbox: BBox | None = None
    allows_coordinate_fallback: bool = False
    container: str = ""
    class_name: str = ""


class PageSnapshot(BaseModel):
    """页面快照，包含元素列表与可选的截图信息。"""

    url: str
    title: str
    elements: list[ElementDescriptor] = Field(default_factory=list)
    alerts: list[AlertDescriptor] = Field(default_factory=list)
    scroll_signature: str = ""
    screenshot_base64: str = ""
    screenshot_path: str | None = None
    width: int = 0
    height: int = 0
    timestamp: float = Field(default_factory=time.time)
    snapshot_id: str = ""
    extracted_count: int = 0
    dropped_count: int = 0
    extraction_mode: str = "builtin"
    custom_js_sha256: str = ""
    dropped_refs: list[str] = Field(default_factory=list)
    settle_timeout: bool = False
    interactive_count: int = 0
    text_count: int = 0
    truncated_by_cap: bool = False
    cap_interactive: int = 0
    cap_text: int = 0
    vision_used: bool = False


class ActionError(Exception):
    """动作执行失败时抛出的结构化异常。"""

    def __init__(
        self,
        *,
        error_type: ErrorType,
        message: str,
        suggestions: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.message = message
        self.suggestions = suggestions or []
