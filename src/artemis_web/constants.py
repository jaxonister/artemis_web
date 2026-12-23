"""全局枚举、错误码与状态定义。

所有枚举集中在此文件维护，业务代码不得自行定义裸字符串状态。
"""

from enum import Enum


class ErrorType(str, Enum):
    """动作与任务执行过程中可能出现的错误类型。"""

    NOT_FOUND = "not_found"
    NOT_VISIBLE = "not_visible"
    DISABLED = "disabled"
    AMBIGUOUS = "ambiguous"
    COVERED = "covered"
    STALE_REF = "stale_ref"
    TIMEOUT = "timeout"
    NAVIGATION_ERROR = "navigation_error"
    CUSTOM_JS_ERROR = "custom_js_error"
    OCR_ERROR = "ocr_error"
    ANTI_BOT_BLOCKED = "anti_bot_blocked"
    LLM_ERROR = "llm_error"
    UNKNOWN = "unknown"


class TaskStatus(str, Enum):
    """后台任务生命周期状态。"""

    PENDING = "pending"
    RUNNING = "running"
    WAITING_FOR_HUMAN = "waiting_for_human"
    SUCCESS = "success"
    FAILED = "failed"
    STOPPED = "stopped"


class RunOutcomeStatus(str, Enum):
    """单次 Flash 循环的最终结论。"""

    SUCCESS = "success"
    FAILED = "failed"
    STOPPED = "stopped"
    WAITING_FOR_HUMAN = "waiting_for_human"
