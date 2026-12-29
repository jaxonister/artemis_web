"""LLM 结构化动作 Schema。"""

import json
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)

from artemis_web.config.constants import (
    DEFAULT_ACTION_TIMEOUT_MS,
    DEFAULT_DOWNLOAD_TIMEOUT_MS,
    DEFAULT_DRAG_DURATION_MS,
    DEFAULT_DRAG_STEPS,
    MAX_VIEWPORT_DIMENSION,
)
from artemis_web.llm.parser import ActionParseError


class BaseActionModel(BaseModel):
    """所有动作的公共字段。"""

    model_config = ConfigDict(extra="forbid")

    reason: str = ""
    # 模型可选输出的进度记忆，仅进入对话历史，不参与动作身份比较与序列化。
    memory: str = Field(default="", exclude=True)


class ClickAction(BaseActionModel):
    """点击动作。"""

    action: Literal["click"] = "click"
    ref: str
    force: bool = False
    dialog_text: str | None = None
    dialog_action: Literal["accept", "dismiss"] = "accept"


class FillAction(BaseActionModel):
    """直接设值（快速填表）。"""

    action: Literal["fill"] = "fill"
    ref: str
    text: str
    submit: bool = False


class TypeAction(BaseActionModel):
    """逐字输入，触发 keydown/keyup/input 事件。"""

    action: Literal["type"] = "type"
    ref: str
    text: str
    clear_first: bool = True
    delay_ms: int = 50


class ClearAction(BaseActionModel):
    """清空输入框或可编辑区域。"""

    action: Literal["clear"] = "clear"
    ref: str


class FocusAction(BaseActionModel):
    """聚焦元素。"""

    action: Literal["focus"] = "focus"
    ref: str


class FocusAndClearAction(BaseActionModel):
    """聚焦并清空。"""

    action: Literal["focus_and_clear"] = "focus_and_clear"
    ref: str


class EraseAction(BaseActionModel):
    """删除指定数量的字符。"""

    action: Literal["erase"] = "erase"
    ref: str
    chars: int = 1


class UploadAction(BaseActionModel):
    """选择文件上传。"""

    action: Literal["upload"] = "upload"
    ref: str
    files: list[str]


class DownloadAction(BaseActionModel):
    """点击目标元素并等待文件下载。"""

    action: Literal["download"] = "download"
    ref: str
    filename: str | None = None
    timeout_ms: int = Field(default=DEFAULT_DOWNLOAD_TIMEOUT_MS, ge=1)


class NavigateAction(BaseActionModel):
    """导航动作。"""

    action: Literal["navigate"] = "navigate"
    url: str


class HistoryAction(BaseActionModel):
    """浏览器前进/后退。"""

    action: Literal["history"] = "history"
    direction: Literal["back", "forward"]


class ReloadAction(BaseActionModel):
    """刷新页面。"""

    action: Literal["reload"] = "reload"


class TabsAction(BaseActionModel):
    """标签页管理。"""

    action: Literal["tabs"] = "tabs"
    operation: Literal["list", "new", "switch", "close"] = "list"
    index: int | None = None
    url: str | None = None


class PressKeyAction(BaseActionModel):
    """按键动作，支持组合键如 Control+A。"""

    action: Literal["press_key"] = "press_key"
    key: str
    ref: str | None = None


class ScrollAction(BaseActionModel):
    """滚动页面或容器。"""

    action: Literal["scroll"] = "scroll"
    direction: Literal["up", "down", "left", "right"] = "down"
    ref: str | None = None
    to: Literal["top", "bottom", "element"] | None = None
    delta_x: int = 0
    delta_y: int = 0


class SelectAction(BaseActionModel):
    """下拉选择，支持 value/label/index。"""

    action: Literal["select"] = "select"
    ref: str
    by: Literal["value", "label", "index"] = "value"
    value: str | None = None
    label: str | None = None
    index: int | None = None


class ChooseAction(BaseActionModel):
    """自定义下拉/Combobox 选择。"""

    action: Literal["choose"] = "choose"
    ref: str
    option: str | None = None
    option_ref: str | None = None
    index: int | None = Field(default=None, ge=0)
    exact: bool = False
    timeout_ms: int = Field(default=DEFAULT_ACTION_TIMEOUT_MS, ge=1)

    @field_validator("ref")
    @classmethod
    def _ref_must_not_be_blank(cls, value: str) -> str:
        """拒绝空 ref。"""
        if not value.strip():
            raise ValueError("choose 需要非空 ref")
        return value

    @model_validator(mode="after")
    def _validate_choice_fields(self) -> "ChooseAction":
        """option / option_ref / index 必须且只能提供一个。"""
        for field_name in ("option", "option_ref"):
            value = getattr(self, field_name)
            if value is not None and not str(value).strip():
                raise ValueError(f"choose {field_name} 不能为空白")
        provided = [
            name
            for name in ("option", "option_ref", "index")
            if getattr(self, name) is not None
        ]
        if len(provided) != 1:
            raise ValueError(
                "choose 需要且只能提供 option / option_ref / index 之一"
            )
        return self


_DATE_VALUE_PATTERN = re.compile(
    r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2})?$"
)


class DateAction(BaseActionModel):
    """设置日期或日期时间组件。"""

    action: Literal["date"] = "date"
    ref: str
    value: str
    timeout_ms: int = Field(default=DEFAULT_ACTION_TIMEOUT_MS, ge=1)

    @field_validator("ref")
    @classmethod
    def _ref_must_not_be_blank(cls, value: str) -> str:
        """拒绝空 ref。"""
        if not value.strip():
            raise ValueError("date 需要非空 ref")
        return value

    @field_validator("value")
    @classmethod
    def _value_must_be_iso_date(cls, value: str) -> str:
        """校验 YYYY-MM-DD 或 YYYY-MM-DDTHH:mm 格式与真实日期。"""
        if not _DATE_VALUE_PATTERN.match(value):
            raise ValueError(
                "date value 需为 YYYY-MM-DD 或 YYYY-MM-DDTHH:mm"
            )
        date_format = "%Y-%m-%dT%H:%M" if "T" in value else "%Y-%m-%d"
        try:
            datetime.strptime(value, date_format)
        except ValueError as error:
            raise ValueError(f"date value 不是合法日期：{value}") from error
        return value


class CheckAction(BaseActionModel):
    """勾选动作。"""

    action: Literal["check"] = "check"
    ref: str
    checked: bool = True


class HoverAction(BaseActionModel):
    """悬停动作。"""

    action: Literal["hover"] = "hover"
    ref: str


class LongPressAction(BaseActionModel):
    """长按动作。"""

    action: Literal["long_press"] = "long_press"
    ref: str
    duration_ms: int = 800


class DoubleClickAction(BaseActionModel):
    """双击动作。"""

    action: Literal["double_click"] = "double_click"
    ref: str


class RightClickAction(BaseActionModel):
    """右键动作。"""

    action: Literal["right_click"] = "right_click"
    ref: str


class DragAction(BaseActionModel):
    """元素到元素拖拽。"""

    action: Literal["drag"] = "drag"
    from_ref: str
    to_ref: str
    duration_ms: int = 500


class SwipeAction(BaseActionModel):
    """页面或容器滑动手势。"""

    action: Literal["swipe"] = "swipe"
    ref: str | None = None
    direction: Literal["up", "down", "left", "right"] = "up"
    distance_percent: int = Field(default=60, ge=1, le=100)
    duration_ms: int = 500


class ClickXYAction(BaseActionModel):
    """按视口坐标点击，用于视觉兜底。"""

    action: Literal["click_xy"] = "click_xy"
    x: float
    y: float


class DragXYAction(BaseActionModel):
    """按视口坐标执行鼠标拖拽。"""

    action: Literal["drag_xy"] = "drag_xy"
    from_x: float
    from_y: float
    to_x: float
    to_y: float
    steps: int = Field(default=DEFAULT_DRAG_STEPS, ge=1)
    duration_ms: int = Field(default=DEFAULT_DRAG_DURATION_MS, ge=0)


class ViewportAction(BaseActionModel):
    """调整当前页面视口尺寸。"""

    action: Literal["viewport"] = "viewport"
    width: int = Field(gt=0, le=MAX_VIEWPORT_DIMENSION)
    height: int = Field(gt=0, le=MAX_VIEWPORT_DIMENSION)


class StorageAction(BaseActionModel):
    """读写页面 localStorage / sessionStorage。"""

    action: Literal["storage"] = "storage"
    scope: Literal["local", "session"]
    operation: Literal["get", "set", "remove", "clear"]
    key: str | None = None
    value: str | None = None

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "StorageAction":
        """按操作校验 key/value 必填项。"""
        if self.operation in {"get", "remove"} and not self.key:
            raise ValueError(f"storage {self.operation} 需要非空 key")
        if self.operation == "set":
            if not self.key:
                raise ValueError("storage set 需要非空 key")
            if self.value is None:
                raise ValueError("storage set 需要 value")
        return self


class ClipboardAction(BaseActionModel):
    """读写系统剪贴板。"""

    action: Literal["clipboard"] = "clipboard"
    operation: Literal["read", "write"]
    text: str | None = None

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "ClipboardAction":
        """write 必须提供 text；read 不接收 text。"""
        if self.operation == "write" and self.text is None:
            raise ValueError("clipboard write 需要 text")
        if self.operation == "read" and self.text is not None:
            raise ValueError("clipboard read 不接受 text")
        return self


class CookieAction(BaseActionModel):
    """读取或管理浏览器上下文 cookie。"""

    action: Literal["cookie"] = "cookie"
    operation: Literal["list", "set", "delete", "clear"]
    name: str | None = None
    value: str | None = None
    url: str | None = None
    domain: str | None = None
    path: str | None = None

    @model_validator(mode="after")
    def _validate_operation_fields(self) -> "CookieAction":
        """按操作校验 name/value 与作用域字段。"""
        if self.operation == "set":
            if not self.name:
                raise ValueError("cookie set 需要非空 name")
            if self.value is None:
                raise ValueError("cookie set 需要 value")
        if self.operation == "delete":
            if not self.name:
                raise ValueError("cookie delete 需要非空 name")
            if not self.url and not self.domain:
                raise ValueError("cookie delete 需要 url 或 domain")
        return self


class KeyDownAction(BaseActionModel):
    """按住键盘按键（配合 key_up 使用）。"""

    action: Literal["key_down"] = "key_down"
    key: str = Field(min_length=1)

    @field_validator("key")
    @classmethod
    def _key_must_not_be_blank(cls, value: str) -> str:
        """拒绝仅空白字符的按键名。"""
        if not value.strip():
            raise ValueError("key 不能为空白")
        return value


class KeyUpAction(BaseActionModel):
    """抬起键盘按键。"""

    action: Literal["key_up"] = "key_up"
    key: str = Field(min_length=1)

    @field_validator("key")
    @classmethod
    def _key_must_not_be_blank(cls, value: str) -> str:
        """拒绝仅空白字符的按键名。"""
        if not value.strip():
            raise ValueError("key 不能为空白")
        return value


class SequenceStep(BaseModel):
    """原子点击序列中的一步。"""

    model_config = ConfigDict(extra="forbid")

    action: Literal["click", "fill", "type", "press_key"]
    ref: str | None = None
    text: str = ""
    key: str = ""
    reason: str = ""
    dialog_text: str | None = None
    dialog_action: Literal["accept", "dismiss"] = "accept"


class ClickSequenceAction(BaseActionModel):
    """原子连续动作，用于瞬态 UI。"""

    action: Literal["click_sequence"] = "click_sequence"
    steps: list[SequenceStep]


class AssertAction(BaseActionModel):
    """断言动作。"""

    action: Literal["assert"] = "assert"
    kind: Literal[
        "visible",
        "hidden",
        "text_contains",
        "text_equals",
        "value_equals",
        "checked",
        "enabled",
        "url_contains",
        "url_equals",
        "title_contains",
        "count",
        "attribute_equals",
        "alert_contains",
        "alert_absent",
        "no_error_alert",
        "page_text_contains",
        "page_text_not_contains",
        "url_not_contains",
        "title_equals",
        "value_contains",
        "attribute_contains",
        "text_not_contains",
        "download_exists",
        "response_status",
        "dialog_message_contains",
    ]
    ref: str | None = None
    value: str | None = None
    attribute: str | None = None
    checked: bool | None = None
    expected: int | None = None


class ReadAction(BaseActionModel):
    """只读读取页面或元素信息。"""

    action: Literal["read"] = "read"
    kind: Literal[
        "text",
        "value",
        "attribute",
        "title",
        "url",
        "count",
        "alerts",
        "table",
        "downloads",
        "native_dialogs",
        "responses",
        "frame",
    ] = "text"
    ref: str | None = None
    attribute: str | None = None
    frame_index: int | None = None


class WaitAction(BaseActionModel):
    """等待时间或页面条件。"""

    action: Literal["wait"] = "wait"
    kind: Literal[
        "seconds",
        "element_visible",
        "element_hidden",
        "text",
        "url",
        "network_idle",
        "response",
    ] = "seconds"
    seconds: float = 1.0
    ref: str | None = None
    value: str | None = None
    timeout_ms: int = 5000
    status: int | None = None
    method: str | None = None


class ScreenshotAction(BaseActionModel):
    """主动截图。"""

    action: Literal["screenshot"] = "screenshot"
    full_page: bool = False
    name: str = ""


class EvalJsAction(BaseActionModel):
    """执行 JS，默认关闭。"""

    action: Literal["eval_js"] = "eval_js"
    script: str
    ref: str | None = None


class RequestHumanAction(BaseActionModel):
    """请求人工接管。"""

    action: Literal["request_human"] = "request_human"
    message: str = ""


class FinishAction(BaseActionModel):
    """结束任务。"""

    action: Literal["finish"] = "finish"
    status: Literal["success", "failed"] = "success"
    summary: str = ""


class DismissOverlaysAction(BaseActionModel):
    """一次性关闭当前所有非表单类弹窗。"""

    action: Literal["dismiss_overlays"] = "dismiss_overlays"
    max_count: int = Field(default=5, ge=1, le=10)


class OcrAction(BaseActionModel):
    """对图片元素执行 OCR。"""

    action: Literal["ocr"] = "ocr"
    ref: str | None = None
    selector: str | None = None
    xpath: str | None = None


class SolveCaptchaAction(BaseActionModel):
    """识别输入框旁的验证码图片并填入。"""

    action: Literal["solve_captcha"] = "solve_captcha"
    input_ref: str
    image_ref: str | None = None


BatchStep = Annotated[
    ClickAction
    | FillAction
    | TypeAction
    | ClearAction
    | CheckAction
    | SelectAction
    | PressKeyAction
    | HoverAction
    | WaitAction,
    Field(discriminator="action"),
]


class BatchAction(BaseActionModel):
    """一次 LLM 调用后执行的确定性子动作序列。"""

    action: Literal["batch"] = "batch"
    steps: list[BatchStep] = Field(min_length=1, max_length=12)


Action = Annotated[
    ClickAction
    | FillAction
    | TypeAction
    | ClearAction
    | FocusAction
    | FocusAndClearAction
    | EraseAction
    | UploadAction
    | NavigateAction
    | HistoryAction
    | ReloadAction
    | TabsAction
    | PressKeyAction
    | ScrollAction
    | SelectAction
    | ChooseAction
    | DateAction
    | CheckAction
    | HoverAction
    | LongPressAction
    | DoubleClickAction
    | RightClickAction
    | DragAction
    | DragXYAction
    | SwipeAction
    | ClickXYAction
    | ViewportAction
    | DownloadAction
    | StorageAction
    | CookieAction
    | ClipboardAction
    | KeyDownAction
    | KeyUpAction
    | ClickSequenceAction
    | BatchAction
    | DismissOverlaysAction
    | OcrAction
    | SolveCaptchaAction
    | AssertAction
    | ReadAction
    | WaitAction
    | ScreenshotAction
    | EvalJsAction
    | RequestHumanAction
    | FinishAction,
    Field(discriminator="action"),
]

_ACTION_ADAPTER = TypeAdapter(Action)

# 每个动作的最小正确写法，用于精简后的解析错误提示。
_MINIMAL_ACTION_EXAMPLES: dict[str, dict] = {
    "click": {"action": "click", "ref": "e1"},
    "fill": {"action": "fill", "ref": "e1", "text": "内容"},
    "type": {"action": "type", "ref": "e1", "text": "内容"},
    "clear": {"action": "clear", "ref": "e1"},
    "focus": {"action": "focus", "ref": "e1"},
    "focus_and_clear": {"action": "focus_and_clear", "ref": "e1"},
    "erase": {"action": "erase", "ref": "e1", "chars": 1},
    "upload": {"action": "upload", "ref": "e1", "files": ["/path/file"]},
    "download": {"action": "download", "ref": "e1", "filename": "file"},
    "navigate": {"action": "navigate", "url": "https://example.com"},
    "history": {"action": "history", "direction": "back"},
    "reload": {"action": "reload"},
    "tabs": {"action": "tabs", "operation": "list"},
    "press_key": {"action": "press_key", "key": "Enter"},
    "scroll": {"action": "scroll", "direction": "down"},
    "select": {"action": "select", "ref": "e1", "value": "选项值"},
    "choose": {"action": "choose", "ref": "e1", "option": "选项文本"},
    "date": {"action": "date", "ref": "e1", "value": "2026-01-01"},
    "check": {"action": "check", "ref": "e1", "checked": True},
    "hover": {"action": "hover", "ref": "e1"},
    "long_press": {"action": "long_press", "ref": "e1"},
    "double_click": {"action": "double_click", "ref": "e1"},
    "right_click": {"action": "right_click", "ref": "e1"},
    "drag": {"action": "drag", "from_ref": "e1", "to_ref": "e2"},
    "drag_xy": {
        "action": "drag_xy",
        "from_x": 100,
        "from_y": 100,
        "to_x": 200,
        "to_y": 200,
    },
    "swipe": {"action": "swipe", "direction": "up"},
    "click_xy": {"action": "click_xy", "x": 100, "y": 100},
    "viewport": {"action": "viewport", "width": 390, "height": 844},
    "storage": {
        "action": "storage",
        "scope": "local",
        "operation": "get",
        "key": "key",
    },
    "cookie": {"action": "cookie", "operation": "list"},
    "clipboard": {"action": "clipboard", "operation": "read"},
    "key_down": {"action": "key_down", "key": "Control"},
    "key_up": {"action": "key_up", "key": "Control"},
    "click_sequence": {
        "action": "click_sequence",
        "steps": [{"action": "click", "ref": "e1"}],
    },
    "batch": {
        "action": "batch",
        "steps": [
            {"action": "fill", "ref": "e1", "text": "内容"},
            {"action": "click", "ref": "e2"},
        ],
    },
    "dismiss_overlays": {"action": "dismiss_overlays", "max_count": 5},
    "ocr": {"action": "ocr", "ref": "e1"},
    "solve_captcha": {"action": "solve_captcha", "input_ref": "e1"},
    "assert": {"action": "assert", "kind": "url_contains", "value": "/"},
    "read": {"action": "read", "kind": "text"},
    "wait": {"action": "wait", "kind": "seconds", "seconds": 1},
    "screenshot": {"action": "screenshot"},
    "eval_js": {"action": "eval_js", "script": "() => true"},
    "request_human": {"action": "request_human", "message": "请处理验证码"},
    "finish": {"action": "finish", "status": "success", "summary": "完成"},
}


def _normalize_scroll(data: dict) -> dict:
    """只归一化语义明确的 scroll 写法，其它情况留给报错重试。"""
    direction = data.get("direction")
    to = data.get("to")
    if direction in {"bottom", "top"} and to in {None, direction}:
        return {
            **data,
            "direction": "down" if direction == "bottom" else "up",
            "to": direction,
        }
    if direction == "to" and to in {"bottom", "top"}:
        return {
            **data,
            "direction": "down" if to == "bottom" else "up",
        }
    return data


def _normalize_wait(data: dict) -> dict:
    """wait(kind=seconds) 提供数字 value 且缺少 seconds 时转为 seconds。"""
    kind = data.get("kind", "seconds")
    if kind != "seconds" or "seconds" in data or "value" not in data:
        return data
    value = data.get("value")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return data
    normalized = dict(data)
    normalized["seconds"] = value
    normalized.pop("value", None)
    return normalized


def _is_non_blank_text(value: object) -> bool:
    """判断值是否为非空白字符串。"""
    return isinstance(value, str) and bool(value.strip())


def _normalize_select(data: dict) -> dict:
    """对 select 字段错位做安全归一化。

    ``by="value"`` 缺少有效 ``value`` 但提供了 ``label`` 时改为
    ``by="label"``；``by="label"`` 缺少有效 ``label`` 但提供了 ``value``
    时把 ``value`` 作为 ``label``。两个字段都提供或都为空时不猜测。
    """
    by = data.get("by", "value")
    value = data.get("value")
    label = data.get("label")
    has_value = _is_non_blank_text(value)
    has_label = _is_non_blank_text(label)
    if by == "value" and not has_value and has_label:
        return {**data, "by": "label"}
    if by == "label" and not has_label and has_value:
        return {**data, "label": value}
    return data


def normalize_action_data(data: object) -> object:
    """对模型输出做少量语义明确的安全归一化。

    处理 ``scroll`` 方向、``wait(kind=seconds)`` 数字 value 与
    ``select`` 的 value/label 字段错位三类无歧义情况，并递归归一化
    ``batch.steps``；不猜测其它字段。

    :param data: 模型返回的原始数据。
    :return: 归一化后的副本；无法识别时原样返回。
    """
    if not isinstance(data, dict):
        return data
    action_name = data.get("action")
    normalized = data
    if action_name == "scroll":
        normalized = _normalize_scroll(normalized)
    elif action_name == "wait":
        normalized = _normalize_wait(normalized)
    elif action_name == "select":
        normalized = _normalize_select(normalized)
    if action_name == "batch" and isinstance(normalized.get("steps"), list):
        normalized = dict(normalized)
        normalized["steps"] = [
            normalize_action_data(step)
            for step in normalized["steps"]
        ]
    return normalized


def _type_name(value: object) -> str:
    """返回中文友好的值类型名称。"""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "布尔值"
    if isinstance(value, int):
        return "整数"
    if isinstance(value, float):
        return "数字"
    if isinstance(value, str):
        return "字符串"
    if isinstance(value, list):
        return "数组"
    if isinstance(value, dict):
        return "对象"
    return type(value).__name__


def _format_expected_tags(expected_tags: object) -> str:
    """把 Pydantic 的 expected_tags 字符串整理为斜杠分隔列表。"""
    text = str(expected_tags or "")
    tags = re.findall(r"'([^']+)'", text)
    return "/".join(tags) if tags else text


def _extract_loc_parts(
    *,
    loc: tuple,
    action_name: str,
) -> tuple[int | None, str, str]:
    """从 Pydantic 错误位置解析子步骤序号、动作名与字段名。"""
    parts = list(loc)
    substep_index: int | None = None
    if (
        len(parts) >= 3
        and parts[0] == "batch"
        and parts[1] == "steps"
        and isinstance(parts[2], int)
    ):
        substep_index = parts[2]
        parts = parts[3:]
    if parts and isinstance(parts[0], str) and len(parts) > 1:
        action_tag = parts[0]
        parts = parts[1:]
    else:
        action_tag = action_name
    field = next(
        (str(part) for part in parts if isinstance(part, str)),
        "",
    )
    return substep_index, action_tag, field


def _describe_validation_error(
    *,
    error_item: dict,
    action_name: str,
    data: object,
    forced_substep_index: int | None = None,
) -> tuple[str, str, str, str, int | None]:
    """把单条 Pydantic 错误转换为简短中文描述。

    :return: (子步骤前缀、字段名、错误描述、错误类别、子步骤序号)。
    """
    loc = tuple(error_item.get("loc") or ())
    error_type = str(error_item.get("type") or "")
    input_value = error_item.get("input")
    ctx = error_item.get("ctx") or {}
    substep_index, action_tag, field = _extract_loc_parts(
        loc=loc,
        action_name=action_name,
    )
    if forced_substep_index is not None:
        substep_index = forced_substep_index
    sub_action = action_tag
    if substep_index is not None:
        raw_steps = (
            data.get("steps") if isinstance(data, dict) else None
        )
        if (
            (not sub_action or sub_action == action_name)
            and isinstance(raw_steps, list)
            and 0 <= substep_index < len(raw_steps)
            and isinstance(raw_steps[substep_index], dict)
        ):
            raw_action = raw_steps[substep_index].get("action")
            if isinstance(raw_action, str) and raw_action:
                sub_action = raw_action
        if forced_substep_index is not None and not sub_action:
            sub_action = action_name
        sub_action = sub_action or action_name
    else:
        sub_action = action_name
    if error_type == "missing":
        detail = f"缺少必填字段 {field or '未知字段'}"
    elif error_type == "extra_forbidden":
        detail = f"包含不允许的字段 {field or '未知字段'}"
    elif error_type == "literal_error":
        expected = str(ctx.get("expected") or error_item.get("msg") or "")
        detail = (
            f"字段 {field} 的值 {input_value!r} 不合法，"
            f"允许值：{expected}"
        )
    elif error_type == "union_tag_invalid":
        expected = _format_expected_tags(ctx.get("expected_tags"))
        detail = (
            f"不支持的动作 {ctx.get('tag') or input_value!r}，"
            f"允许值：{expected}"
        )
        field = "action"
    elif error_type in {"string_type", "int_type", "float_type", "bool_type",
                         "list_type", "dict_type"}:
        expected = {
            "string_type": "字符串",
            "int_type": "整数",
            "float_type": "数字",
            "bool_type": "布尔值",
            "list_type": "数组",
            "dict_type": "对象",
        }[error_type]
        detail = (
            f"字段 {field or '值'} 需要{expected}，"
            f"实际为{_type_name(input_value)}"
        )
    elif error_type in {"int_parsing", "float_parsing", "bool_parsing"}:
        expected = {
            "int_parsing": "整数",
            "float_parsing": "数字",
            "bool_parsing": "布尔值",
        }[error_type]
        detail = (
            f"字段 {field or '值'} 需要{expected}，"
            f"实际为{_type_name(input_value)}"
        )
    elif error_type == "value_error":
        message = str(error_item.get("msg") or "")
        if message.startswith("Value error, "):
            message = message[len("Value error, "):]
        detail = message or f"字段 {field} 校验失败"
    elif error_type in {"greater_than", "greater_than_equal",
                         "less_than", "less_than_equal"}:
        detail = f"字段 {field or '值'} 超出范围：{error_item.get('msg')}"
    elif error_type in {"string_too_short", "too_short"}:
        detail = f"字段 {field or '值'} 不能为空或过短"
    elif error_type in {"string_too_long", "too_long"}:
        detail = f"字段 {field or '值'} 过长"
    else:
        detail = (
            f"字段 {field or '值'} 不合法："
            f"{error_item.get('msg') or error_type}"
        )
    substep_label = ""
    if substep_index is not None:
        substep_label = (
            f"batch 第 {substep_index + 1} 个子步骤"
            f"（{sub_action or '未知动作'}）"
        )
    category = (
        f"{sub_action or action_name or 'unknown'}:"
        f"{field or error_type}:{error_type}"
    )
    return substep_label, field, detail, category, substep_index


def format_action_parse_error(
    data: object,
    error: ValidationError,
    *,
    substep_index: int | None = None,
) -> tuple[str, str]:
    """把 Pydantic 校验错误压缩为简短中文提示。

    :param data: 待校验的数据。
    :param error: Pydantic 校验错误。
    :param substep_index: 已知的 batch 子步骤下标（从 0 开始）。
    :return: (错误信息, 错误类别)。
    """
    action_name = (
        str(data.get("action"))
        if isinstance(data, dict) and data.get("action") is not None
        else ""
    )
    errors = error.errors()
    if not errors:
        return (
            f"动作 {action_name or '未知'} 不合法；"
            '正确写法：{"action": "click", "ref": "e1"}',
            "unknown:unknown",
        )
    error_item = errors[0]
    (
        substep_label,
        field,
        detail,
        category,
        resolved_substep,
    ) = _describe_validation_error(
        error_item=error_item,
        action_name=action_name,
        data=data,
        forced_substep_index=substep_index,
    )
    if resolved_substep is not None:
        if substep_label:
            prefix = substep_label
        else:
            prefix = f"batch 第 {resolved_substep + 1} 个子步骤（{action_name or '未知动作'}）"
    else:
        prefix = f"动作 {action_name or '未知'}"
    sub_action = category.split(":", 1)[0]
    example = _MINIMAL_ACTION_EXAMPLES.get(sub_action)
    if example is None:
        example = _MINIMAL_ACTION_EXAMPLES["click"]
    example_text = json.dumps(example, ensure_ascii=False)
    message = f"{prefix}：{detail}；正确写法：{example_text}"
    return message, category


def parse_action(data: dict) -> Action:
    """把模型返回的字典校验为动作对象。

    :param data: 模型返回的原始字典。
    :return: 强类型动作对象。
    :raises ActionParseError: 校验失败时。
    """
    normalized = normalize_action_data(data)
    try:
        return _ACTION_ADAPTER.validate_python(normalized)
    except ValidationError as error:
        message, category = format_action_parse_error(normalized, error)
        raise ActionParseError(message, category=category) from error


def _validate_split_step(
    *,
    step: object,
    index: int,
    top_reason: str,
    top_memory: str,
    is_last: bool,
) -> Action:
    """校验 batch 拆分后的单个顶层子动作。"""
    if not isinstance(step, dict):
        raise ActionParseError(
            f"batch 第 {index + 1} 个子步骤不是 JSON 对象；"
            '正确写法：{"action": "click", "ref": "e1"}',
            category="batch:not_object:dict_type",
        )
    try:
        parsed = _ACTION_ADAPTER.validate_python(step)
    except ValidationError as error:
        message, category = format_action_parse_error(
            step,
            error,
            substep_index=index,
        )
        raise ActionParseError(message, category=category) from error
    if isinstance(parsed, BatchAction):
        raise ActionParseError(
            f"batch 第 {index + 1} 个子步骤不支持嵌套 batch；"
            '正确写法：{"action": "click", "ref": "e1"}',
            category="batch:nested:invalid",
        )
    updates: dict[str, object] = {}
    if not parsed.reason and top_reason:
        updates["reason"] = top_reason
    if is_last and not parsed.memory and top_memory:
        updates["memory"] = top_memory
    if updates:
        parsed = parsed.model_copy(update=updates)
    return parsed


def parse_actions(data: object) -> list[Action]:
    """解析模型输出，必要时把非法 batch 拆成单步动作。

    当 ``batch`` 因包含 batch 不支持的合法顶层动作或超过 12 步而被校验
    拒绝时，按原始顺序拆分为单步动作列表；子动作本身非法时在执行任何
    子步骤前整体报错，并指出具体子步骤与字段。

    :param data: 模型返回的原始数据。
    :return: 待执行的动作列表（单动作返回单元素列表）。
    :raises ActionParseError: 无法解析或子动作非法时。
    """
    if not isinstance(data, dict):
        raise ActionParseError(
            "动作必须是 JSON 对象；"
            '正确写法：{"action": "click", "ref": "e1"}',
            category="not_object:dict_type",
        )
    normalized = normalize_action_data(data)
    try:
        return [_ACTION_ADAPTER.validate_python(normalized)]
    except ValidationError as error:
        if normalized.get("action") != "batch":
            message, category = format_action_parse_error(
                normalized,
                error,
            )
            raise ActionParseError(message, category=category) from error
    steps = normalized.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ActionParseError(
            "动作 batch 需要非空 steps 数组；"
            '正确写法：{"action": "batch", "steps": '
            '[{"action": "click", "ref": "e1"}]}',
            category="batch:steps:invalid",
        )
    top_reason = str(normalized.get("reason") or "")
    top_memory = str(normalized.get("memory") or "")
    actions: list[Action] = []
    for index, step in enumerate(steps):
        actions.append(
            _validate_split_step(
                step=step,
                index=index,
                top_reason=top_reason,
                top_memory=top_memory,
                is_last=index == len(steps) - 1,
            )
        )
    return actions
