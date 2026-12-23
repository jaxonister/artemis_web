"""LLM 结构化动作 Schema。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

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


class SequenceStep(BaseModel):
    """原子点击序列中的一步。"""

    model_config = ConfigDict(extra="forbid")

    action: Literal["click", "fill", "type", "press_key"]
    ref: str | None = None
    text: str = ""
    key: str = ""
    reason: str = ""
    dialog_text: str | None = None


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
    ] = "seconds"
    seconds: float = 1.0
    ref: str | None = None
    value: str | None = None
    timeout_ms: int = 5000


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
    | CheckAction
    | HoverAction
    | LongPressAction
    | DoubleClickAction
    | RightClickAction
    | DragAction
    | SwipeAction
    | ClickXYAction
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


def parse_action(data: dict) -> Action:
    """把模型返回的字典校验为动作对象。

    :param data: 模型返回的原始字典。
    :return: 强类型动作对象。
    :raises ActionParseError: 校验失败时。
    """
    try:
        return _ACTION_ADAPTER.validate_python(data)
    except ValidationError as error:
        raise ActionParseError(str(error)) from error
