"""基于 pydantic-settings 的集中配置。"""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from artemis_web.config.constants import (
    DEFAULT_INPUT_ACTION_TIMEOUT_MS,
    DEFAULT_AUTO_DISMISS_OVERLAYS,
    DEFAULT_AUTO_SWITCH_NEW_PAGE,
    DEFAULT_BLOCK_PAGE_DETECTION,
    DEFAULT_BROWSER_ENGINE,
    DEFAULT_BROWSER_HEADLESS,
    DEFAULT_BROWSER_TIMEOUT_MS,
    DEFAULT_CLICK_FEEDBACK_TIMEOUT_MS,
    DEFAULT_CLI_FORCE_EXIT,
    DEFAULT_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS,
    DEFAULT_CUSTOM_JS_FALLBACK_TO_BUILTIN,
    DEFAULT_DRIVER_CLOSE_TIMEOUT_SECONDS,
    DEFAULT_FEEDBACK_TIMEOUT_MS,
    DEFAULT_FINISH_CHECK,
    DEFAULT_FINISH_CHECK_TIMEOUT_SECONDS,
    DEFAULT_HIGHLIGHT_TARGET,
    DEFAULT_MAX_ALERTS_PER_FRAME,
    DEFAULT_MAX_FRAME_DEPTH,
    DEFAULT_MAX_FRAMES,
    DEFAULT_MAX_INTERACTIVE_ELEMENTS,
    DEFAULT_MAX_TEXT_ELEMENTS,
    DEFAULT_OCR_TEMPERATURE,
    DEFAULT_OCR_TIMEOUT_SECONDS,
    DEFAULT_OPENAI_MODEL,
    DEFAULT_OPENAI_TEMPERATURE,
    DEFAULT_STAGNATION_STEPS,
    DEFAULT_STEP_TIMEOUT_SECONDS,
    DEFAULT_TASK_MEMORY,
    DEFAULT_TASK_MAX_STEPS,
    DEFAULT_TASK_TIMEOUT_SECONDS,
    DEFAULT_TRACE_MODE,
    DEFAULT_VIDEO_ENABLED,
    DEFAULT_VIEWPORT_HEIGHT,
    DEFAULT_VIEWPORT_WIDTH,
    DEFAULT_VISION_MODE,
    MAX_VIEWPORT_DIMENSION,
)
from artemis_web.config.paths import (
    DEFAULT_DOWNLOAD_DIR,
    DEFAULT_FILTERS_DIR,
    DEFAULT_LOG_DIR,
    DEFAULT_TRACES_DIR,
    PROJECT_ROOT,
)


class Settings(BaseSettings):
    """ARTEMIS Web 运行时配置。

    所有第三方密钥均从环境变量或 .env 读取，禁止硬编码。
    """

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # LLM 渠道：默认 openai 保持现有行为；opencode_go 只改变渠道行为
    LLM_CHANNEL: Literal["openai", "opencode_go"] = "openai"

    # OpenAI 兼容协议配置（两个渠道共用）
    OPENAI_API_KEY: SecretStr | None = None
    OPENAI_BASE_URL: str | None = None
    OPENAI_MODEL: str = DEFAULT_OPENAI_MODEL
    OPENAI_TEMPERATURE: float = DEFAULT_OPENAI_TEMPERATURE

    # OCR 专用模型；留空时复用 OPENAI_* 配置
    OCR_MODEL: str = ""
    OCR_BASE_URL: str | None = None
    OCR_API_KEY: SecretStr | None = None
    OCR_TEMPERATURE: float = DEFAULT_OCR_TEMPERATURE
    ARTEMIS_WEB_OCR_TIMEOUT_SECONDS: float = (
        DEFAULT_OCR_TIMEOUT_SECONDS
    )

    # 浏览器配置
    BROWSER_ENGINE: Literal["chromium", "firefox", "webkit"] = DEFAULT_BROWSER_ENGINE
    BROWSER_HEADLESS: bool = DEFAULT_BROWSER_HEADLESS
    BROWSER_TIMEOUT_MS: int = DEFAULT_BROWSER_TIMEOUT_MS
    ARTEMIS_WEB_ACTION_TIMEOUT_MS: int = Field(
        default=DEFAULT_INPUT_ACTION_TIMEOUT_MS,
        ge=1,
    )
    BROWSER_VIEWPORT_WIDTH: int = Field(
        default=DEFAULT_VIEWPORT_WIDTH,
        ge=1,
        le=MAX_VIEWPORT_DIMENSION,
    )
    BROWSER_VIEWPORT_HEIGHT: int = Field(
        default=DEFAULT_VIEWPORT_HEIGHT,
        ge=1,
        le=MAX_VIEWPORT_DIMENSION,
    )
    # 登录态（storage_state）文件：包含 cookie/localStorage 等凭证，勿提交仓库
    ARTEMIS_WEB_STORAGE_STATE: Path | None = None
    ARTEMIS_WEB_SAVE_STORAGE_STATE: Path | None = None
    ARTEMIS_WEB_DOWNLOAD_DIR: Path = Field(default=DEFAULT_DOWNLOAD_DIR)

    # 新标签页处理
    ARTEMIS_WEB_AUTO_SWITCH_NEW_PAGE: bool = DEFAULT_AUTO_SWITCH_NEW_PAGE
    ARTEMIS_WEB_MAX_ALERTS_PER_FRAME: int = DEFAULT_MAX_ALERTS_PER_FRAME
    ARTEMIS_WEB_MAX_FRAMES: int = Field(
        default=DEFAULT_MAX_FRAMES,
        ge=1,
    )
    ARTEMIS_WEB_MAX_FRAME_DEPTH: int = Field(
        default=DEFAULT_MAX_FRAME_DEPTH,
        ge=0,
    )

    # 任务配置
    TASK_MAX_STEPS: int = DEFAULT_TASK_MAX_STEPS
    TASK_TIMEOUT_SECONDS: int = DEFAULT_TASK_TIMEOUT_SECONDS
    ALLOW_EVAL_JS: bool = False
    ARTEMIS_WEB_STEP_TIMEOUT_SECONDS: float = Field(
        default=DEFAULT_STEP_TIMEOUT_SECONDS,
        gt=0,
    )
    ARTEMIS_WEB_FEEDBACK_TIMEOUT_MS: int = DEFAULT_FEEDBACK_TIMEOUT_MS
    ARTEMIS_WEB_STAGNATION_STEPS: int = DEFAULT_STAGNATION_STEPS
    ARTEMIS_WEB_VISION_MODE: Literal[
        "off",
        "always",
        "on_demand",
    ] = DEFAULT_VISION_MODE
    ARTEMIS_WEB_HIGHLIGHT_TARGET: bool = DEFAULT_HIGHLIGHT_TARGET
    ARTEMIS_WEB_TRACE_MODE: Literal[
        "full",
        "actions",
        "off",
    ] = DEFAULT_TRACE_MODE
    ARTEMIS_WEB_VIDEO_ENABLED: bool = DEFAULT_VIDEO_ENABLED
    ARTEMIS_WEB_AUTO_DISMISS_OVERLAYS: bool = (
        DEFAULT_AUTO_DISMISS_OVERLAYS
    )
    ARTEMIS_WEB_CLICK_FEEDBACK_TIMEOUT_MS: int = (
        DEFAULT_CLICK_FEEDBACK_TIMEOUT_MS
    )
    ARTEMIS_WEB_CLOSE_TIMEOUT_SECONDS: float = (
        DEFAULT_DRIVER_CLOSE_TIMEOUT_SECONDS
    )
    ARTEMIS_WEB_BLOCK_PAGE_DETECTION: bool = (
        DEFAULT_BLOCK_PAGE_DETECTION
    )
    ARTEMIS_WEB_FINISH_CHECK: bool = DEFAULT_FINISH_CHECK
    ARTEMIS_WEB_FINISH_CHECK_TIMEOUT_SECONDS: float = Field(
        default=DEFAULT_FINISH_CHECK_TIMEOUT_SECONDS,
        gt=0,
    )
    ARTEMIS_WEB_TASK_MEMORY: bool = DEFAULT_TASK_MEMORY
    ARTEMIS_WEB_CLI_FORCE_EXIT: bool = DEFAULT_CLI_FORCE_EXIT

    # 自定义元素过滤器
    ARTEMIS_WEB_CUSTOM_JS_ENABLED: bool = False
    ARTEMIS_WEB_CUSTOM_JS_DIR: Path = Field(default=DEFAULT_FILTERS_DIR)
    # 非 about: 页面 custom JS 返回空数组时的轮询等待超时（秒）
    ARTEMIS_WEB_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS: float = Field(
        default=DEFAULT_CUSTOM_JS_EMPTY_TIMEOUT_SECONDS,
        ge=0.0,
    )
    # custom JS 超时仍为空时是否降级到内置提取器（默认关闭）
    ARTEMIS_WEB_CUSTOM_JS_FALLBACK_TO_BUILTIN: bool = (
        DEFAULT_CUSTOM_JS_FALLBACK_TO_BUILTIN
    )
    ARTEMIS_WEB_MAX_INTERACTIVE_ELEMENTS: int = (
        DEFAULT_MAX_INTERACTIVE_ELEMENTS
    )
    ARTEMIS_WEB_MAX_TEXT_ELEMENTS: int = DEFAULT_MAX_TEXT_ELEMENTS

    # 目录与日志
    ARTEMIS_WEB_TRACES_DIR: Path = Field(default=DEFAULT_TRACES_DIR)
    ARTEMIS_WEB_LOG_DIR: Path = Field(default=DEFAULT_LOG_DIR)
    ARTEMIS_WEB_LOG_LEVEL: str = "INFO"

    @field_validator(
        "ARTEMIS_WEB_TRACES_DIR",
        "ARTEMIS_WEB_LOG_DIR",
        "ARTEMIS_WEB_CUSTOM_JS_DIR",
        "ARTEMIS_WEB_DOWNLOAD_DIR",
        mode="after",
    )
    @classmethod
    def _resolve_project_relative(cls, value: Path) -> Path:
        """把相对目录统一解析到项目根目录。"""
        if value.is_absolute():
            return value
        return (PROJECT_ROOT / value).resolve()

    @field_validator(
        "ARTEMIS_WEB_STORAGE_STATE",
        "ARTEMIS_WEB_SAVE_STORAGE_STATE",
        mode="before",
    )
    @classmethod
    def _blank_optional_path_to_none(cls, value: object) -> object:
        """把 .env 中的空字符串视为未配置。"""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator(
        "ARTEMIS_WEB_STORAGE_STATE",
        "ARTEMIS_WEB_SAVE_STORAGE_STATE",
        mode="after",
    )
    @classmethod
    def _resolve_optional_project_relative(
        cls,
        value: Path | None,
    ) -> Path | None:
        """把可选的相对登录态文件路径解析到项目根目录。"""
        if value is None or value.is_absolute():
            return value
        return (PROJECT_ROOT / value).resolve()


settings = Settings()
