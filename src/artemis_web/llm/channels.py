"""LLM 渠道抽象与任务级客户端工厂。

两个渠道共用 ``OPENAI_*`` 配置，``LLM_CHANNEL`` 只控制渠道行为：``openai``
保持现有请求行为不变，``opencode_go`` 额外注入任务级 ``x-opencode-session``
请求头。任务级客户端由渠道创建，渠道实例同时持有该任务唯一的会话标识。
"""

import uuid
from typing import Protocol

from pydantic import SecretStr

from artemis_web.config.constants import (
    DEFAULT_OPENAI_MODEL,
    DEFAULT_OPENAI_TEMPERATURE,
    DEFAULT_OPENAI_TIMEOUT_SECONDS,
    LLM_CHANNEL_OPENAI,
    LLM_CHANNEL_OPENCODE_GO,
    OPENCODE_GO_SESSION_HEADER,
)
from artemis_web.config.settings import Settings, settings
from artemis_web.llm.client import LLMClient


class LLMChannel(Protocol):
    """LLM 渠道协议：按配置创建客户端并提供可观测元数据。"""

    @property
    def name(self) -> str:
        """渠道名称。"""

    @property
    def model(self) -> str:
        """渠道使用的模型名称。"""

    @property
    def session_id(self) -> str | None:
        """任务级会话 ID；不使用会话标头的渠道返回 None。"""

    def create_client(self) -> LLMClient:
        """创建任务级 LLM 客户端。"""


def resolve_secret_value(
    value: str | SecretStr | None,
) -> str:
    """解析普通字符串或 SecretStr 形式的密钥。"""
    if isinstance(value, SecretStr):
        return value.get_secret_value().strip()
    if isinstance(value, str):
        return value.strip()
    return ""


def resolve_session_id(value: uuid.UUID | str | None) -> str:
    """规范化任务会话 ID；未传入时生成新的 UUID v4。

    :raises ValueError: 传入值不是合法的 UUID v4 时。
    """
    if value is None:
        return str(uuid.uuid4())
    try:
        parsed = value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
    except (ValueError, AttributeError, TypeError) as error:
        raise ValueError(
            f"x-opencode-session 必须是 UUID v4：{value}"
        ) from error
    if parsed.version != 4:
        raise ValueError(f"x-opencode-session 必须是 UUID v4：{value}")
    return str(parsed)


class OpenAIChannel:
    """默认 OpenAI 兼容渠道，保持现有 OPENAI_* 行为不变。"""

    def __init__(
        self,
        *,
        api_key: str | SecretStr | None,
        base_url: str | None = None,
        model: str = DEFAULT_OPENAI_MODEL,
        temperature: float = DEFAULT_OPENAI_TEMPERATURE,
        timeout: float = DEFAULT_OPENAI_TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url
        self._model = model
        self._temperature = temperature
        self._timeout = timeout

    @property
    def name(self) -> str:
        """渠道名称。"""
        return LLM_CHANNEL_OPENAI

    @property
    def model(self) -> str:
        """渠道使用的模型名称。"""
        return self._model

    @property
    def session_id(self) -> str | None:
        """openai 渠道不使用会话标头。"""
        return None

    def create_client(self) -> LLMClient:
        """创建不附加任何自定义请求头的 LLM 客户端。"""
        return LLMClient(
            api_key=self._api_key,
            base_url=self._base_url,
            model=self._model,
            temperature=self._temperature,
            timeout=self._timeout,
            channel=self.name,
        )


class OpenCodeGoChannel:
    """OpenCode Go 渠道，自动注入任务级 UUID v4 会话标头。

    与 :class:`OpenAIChannel` 共用 ``OPENAI_*`` 配置。
    """

    def __init__(
        self,
        *,
        api_key: str | SecretStr | None,
        base_url: str | None = None,
        model: str = DEFAULT_OPENAI_MODEL,
        temperature: float = DEFAULT_OPENAI_TEMPERATURE,
        timeout: float = DEFAULT_OPENAI_TIMEOUT_SECONDS,
        session_id: uuid.UUID | str | None = None,
    ) -> None:
        resolved_key = resolve_secret_value(api_key)
        if not resolved_key:
            raise ValueError(
                "缺少 OPENAI_API_KEY，"
                "使用 opencode_go 渠道时必须配置该密钥"
            )
        resolved_model = model.strip()
        if not resolved_model:
            raise ValueError(
                "缺少 OPENAI_MODEL，"
                "使用 opencode_go 渠道时必须配置模型"
            )
        self._api_key = resolved_key
        self._base_url = base_url
        self._model = resolved_model
        self._temperature = temperature
        self._timeout = timeout
        self._session_id = resolve_session_id(session_id)

    @property
    def name(self) -> str:
        """渠道名称。"""
        return LLM_CHANNEL_OPENCODE_GO

    @property
    def model(self) -> str:
        """渠道使用的模型名称。"""
        return self._model

    @property
    def session_id(self) -> str:
        """当前任务的 UUID v4 会话 ID。"""
        return self._session_id

    def create_client(self) -> LLMClient:
        """创建所有请求都携带同一会话标头的 LLM 客户端。"""
        return LLMClient(
            api_key=self._api_key,
            base_url=self._base_url,
            model=self._model,
            temperature=self._temperature,
            timeout=self._timeout,
            default_headers={
                OPENCODE_GO_SESSION_HEADER: self._session_id,
            },
            channel=self.name,
            session_id=self._session_id,
        )


def build_llm_channel(config: Settings | None = None) -> LLMChannel:
    """按 ``LLM_CHANNEL`` 创建当前任务的渠道。

    每次调用都会创建新的渠道实例；``opencode_go`` 渠道会生成新的
    UUID v4 会话 ID。

    :raises ValueError: 渠道配置缺失或渠道未知时。
    """
    resolved = config if config is not None else settings
    channel_name = resolved.LLM_CHANNEL
    if channel_name == LLM_CHANNEL_OPENAI:
        return OpenAIChannel(
            api_key=resolved.OPENAI_API_KEY,
            base_url=resolved.OPENAI_BASE_URL,
            model=resolved.OPENAI_MODEL,
            temperature=resolved.OPENAI_TEMPERATURE,
        )
    if channel_name == LLM_CHANNEL_OPENCODE_GO:
        return OpenCodeGoChannel(
            api_key=resolved.OPENAI_API_KEY,
            base_url=resolved.OPENAI_BASE_URL,
            model=resolved.OPENAI_MODEL,
            temperature=resolved.OPENAI_TEMPERATURE,
        )
    raise ValueError(f"不支持的 LLM_CHANNEL：{channel_name}")


def create_llm_client(config: Settings | None = None) -> LLMClient:
    """创建当前配置对应的任务级 LLM 客户端。

    一个 CLI ``run`` 任务或一次 MCP ``web_run_task`` 调用应只调用一次，
    以确保任务内复用同一会话 ID、任务间使用不同会话 ID。
    """
    return build_llm_channel(config=config).create_client()
