"""OpenAI 兼容 LLM 客户端。"""

from pydantic import SecretStr
from openai import AsyncOpenAI, BadRequestError

from artemis_web.config.constants import (
    DEFAULT_OPENAI_MODEL,
    DEFAULT_OPENAI_TEMPERATURE,
    DEFAULT_OPENAI_TIMEOUT_SECONDS,
    LLM_CHANNEL_OPENAI,
)
from artemis_web.llm.parser import extract_json
from artemis_web.utils.logger import get_logger

logger = get_logger(__name__)


class LLMClient:
    """基于 OpenAI 兼容协议的异步 JSON 客户端。"""

    def __init__(
        self,
        *,
        api_key: str | SecretStr | None,
        base_url: str | None = None,
        model: str = DEFAULT_OPENAI_MODEL,
        temperature: float = DEFAULT_OPENAI_TEMPERATURE,
        timeout: float = DEFAULT_OPENAI_TIMEOUT_SECONDS,
        default_headers: dict[str, str] | None = None,
        channel: str = LLM_CHANNEL_OPENAI,
        session_id: str | None = None,
    ) -> None:
        resolved_key = (
            api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        )
        if not resolved_key:
            raise ValueError("缺少 OPENAI_API_KEY，无法创建 LLM 客户端")
        client_kwargs: dict = {
            "api_key": resolved_key,
            "base_url": base_url,
            "timeout": timeout,
        }
        if default_headers:
            client_kwargs["default_headers"] = default_headers
        self._client = AsyncOpenAI(**client_kwargs)
        self._model = model
        self._temperature = temperature
        self._channel = channel
        self._session_id = session_id
        self._prompt_tokens = 0
        self._completion_tokens = 0
        self._total_tokens = 0
        self._last_vision_fallback = False

    @property
    def channel(self) -> str:
        """返回创建该客户端的 LLM 渠道名称。"""
        return self._channel

    @property
    def model(self) -> str:
        """返回当前使用的模型名称。"""
        return self._model

    @property
    def session_id(self) -> str | None:
        """返回任务级会话 ID；未使用会话标头的渠道为空。"""
        return self._session_id

    @property
    def vision_fallback(self) -> bool:
        """最近一次请求是否因模型不支持图片而回退纯文本。"""
        return self._last_vision_fallback

    @property
    def usage(self) -> dict[str, int]:
        """返回累计 token 用量。"""
        return {
            "prompt_tokens": self._prompt_tokens,
            "completion_tokens": self._completion_tokens,
            "total_tokens": self._total_tokens,
        }

    def _record_usage(self, response) -> None:
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        self._prompt_tokens += getattr(usage, "prompt_tokens", 0) or 0
        self._completion_tokens += (
            getattr(usage, "completion_tokens", 0) or 0
        )
        self._total_tokens += getattr(usage, "total_tokens", 0) or 0

    async def _create(
        self,
        *,
        messages: list[dict],
        response_format: bool,
    ):
        kwargs: dict = {
            "model": self._model,
            "messages": messages,
            "temperature": self._temperature,
        }
        if response_format:
            kwargs["response_format"] = {"type": "json_object"}
        return await self._client.chat.completions.create(**kwargs)

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """请求模型并返回 JSON 对象。

        :param system: 系统提示词。
        :param user: 用户提示词。
        :param images: 可选 base64 JPEG 图片列表。
        :return: 解析后的 JSON 字典。
        """
        self._last_vision_fallback = False
        text_messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        messages = text_messages
        if images:
            content: list[dict] = [{"type": "text", "text": user}]
            content.extend(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{image}"
                    },
                }
                for image in images
            )
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ]

        try:
            response = await self._create(
                messages=messages,
                response_format=True,
            )
        except BadRequestError as error:
            message = str(error).lower()
            if images and any(
                key in message
                for key in ("image", "vision", "multimodal", "content")
            ):
                self._last_vision_fallback = True
                logger.warning(
                    "模型不支持图片输入，回退纯文本：{}",
                    error,
                )
                messages = text_messages
                try:
                    response = await self._create(
                        messages=messages,
                        response_format=True,
                    )
                except BadRequestError:
                    response = await self._create(
                        messages=messages,
                        response_format=False,
                    )
            else:
                response = await self._create(
                    messages=messages,
                    response_format=False,
                )
        self._record_usage(response)
        content = response.choices[0].message.content or ""
        return extract_json(content)

    async def complete_text(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> str:
        """请求模型并返回纯文本。

        :param system: 系统提示词。
        :param user: 用户提示词。
        :param images: 可选 base64 图片列表（默认按 PNG 处理）。
        :return: 模型返回的文本。
        """
        self._last_vision_fallback = False
        text_messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        messages = text_messages
        if images:
            content: list[dict] = [{"type": "text", "text": user}]
            content.extend(
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{image}"
                    },
                }
                for image in images
            )
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ]
        try:
            response = await self._create(
                messages=messages,
                response_format=False,
            )
        except BadRequestError as error:
            message = str(error).lower()
            if images and any(
                key in message
                for key in ("image", "vision", "multimodal", "content")
            ):
                self._last_vision_fallback = True
                logger.warning(
                    "模型不支持图片输入，回退纯文本：{}",
                    error,
                )
                response = await self._create(
                    messages=text_messages,
                    response_format=False,
                )
            else:
                raise
        self._record_usage(response)
        return (response.choices[0].message.content or "").strip()
