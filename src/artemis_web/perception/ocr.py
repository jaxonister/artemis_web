"""基于多模态模型的 OCR 能力。"""

import asyncio
import re
from typing import Protocol

from artemis_web.config.constants import LLM_CHANNEL_OPENCODE_GO
from artemis_web.config.settings import settings
from artemis_web.llm.channels import (
    OpenAIChannel,
    OpenCodeGoChannel,
    resolve_secret_value,
)
from artemis_web.llm.client import LLMClient


class OcrHandler(Protocol):
    """OCR 处理器协议。"""

    async def recognize(self, image_base64: str) -> str:
        """识别图片文字。"""


class OcrError(Exception):
    """OCR 失败时抛出的异常。"""

    def __init__(self, *, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


_SYSTEM_PROMPT = "你是一个 OCR 文字提取器。"

_USER_PROMPT = (
    "请把图片里的文字原样输出出来。\n"
    "只输出文字本身，不要解释、不要 Markdown、不要加引号。"
)

_REFUSAL_MARKERS = (
    "抱歉",
    "对不起",
    "无法",
    "不能",
    "作为ai",
    "作为人工智能",
    "as an ai",
    "i'm sorry",
    "i am sorry",
    "i cannot",
    "i can't",
    "unable to",
)

_NO_IMAGE_MARKERS = (
    "没有收到图片",
    "未收到图片",
    "未提供图片",
    "请上传",
    "no image",
    "please upload",
    "image is required",
)

_PREFIXES = (
    "图片中的文字是：",
    "图片里的文字是：",
    "图片中的文字：",
    "图片里的文字：",
    "文字内容：",
    "识别结果：",
    "ocr结果：",
    "ocr 结果：",
)


def _clean_text(text: str) -> str:
    """清洗模型返回的 OCR 文本。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1])
    cleaned = cleaned.strip().strip('"').strip("'").strip()
    lowered = cleaned.lower()
    for prefix in _PREFIXES:
        if lowered.startswith(prefix.lower()):
            cleaned = cleaned[len(prefix):].strip()
            break
    lines = [
        line.rstrip()
        for line in cleaned.splitlines()
        if line.strip()
    ]
    return "\n".join(lines).strip()


def sanitize_captcha(text: str) -> str:
    """把 OCR 结果收敛为单行验证码文本。"""
    first_line = next(
        (line.strip() for line in text.splitlines() if line.strip()),
        "",
    )
    return re.sub(r"\s+", "", first_line)


class ModelOcr:
    """调用多模态模型完成图片文字提取。"""

    def __init__(
        self,
        *,
        client: LLMClient,
        timeout_seconds: float = settings.ARTEMIS_WEB_OCR_TIMEOUT_SECONDS,
    ) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def recognize(self, image_base64: str) -> str:
        """识别图片中的文字。

        :param image_base64: base64 编码的 PNG 图片。
        :return: 清洗后的文字。
        :raises OcrError: 模型拒绝、超时、空结果或无法使用图片时。
        """
        try:
            text = await asyncio.wait_for(
                self._client.complete_text(
                    system=_SYSTEM_PROMPT,
                    user=_USER_PROMPT,
                    images=[image_base64],
                ),
                timeout=self._timeout_seconds,
            )
        except asyncio.TimeoutError as error:
            raise OcrError(
                code="ocr_timeout",
                detail=f"超过 {self._timeout_seconds}s",
            ) from error
        except Exception as error:  # noqa: BLE001
            raise OcrError(
                code="ocr_failed",
                detail=str(error),
            ) from error

        if getattr(self._client, "vision_fallback", False):
            raise OcrError(
                code="ocr_unsupported",
                detail="当前模型不支持图片输入，请配置 OCR_MODEL",
            )
        cleaned = _clean_text(text)
        if not cleaned:
            raise OcrError(code="ocr_empty", detail="模型返回空文本")
        lowered = cleaned.lower()
        if any(
            marker in lowered for marker in _NO_IMAGE_MARKERS
        ):
            raise OcrError(
                code="ocr_no_image",
                detail=cleaned[:100],
            )
        if len(cleaned) <= 300 and any(
            marker in lowered for marker in _REFUSAL_MARKERS
        ):
            raise OcrError(
                code="ocr_refused",
                detail=cleaned[:100],
            )
        return cleaned


def _normalize_base_url(value: str | None) -> str:
    """规范化接口地址，便于比较是否指向同一网关。"""
    return (value or "").strip().rstrip("/")


def _uses_opencode_go_gateway() -> bool:
    """opencode_go 渠道下 OCR 是否仍走共用 OPENAI_* 网关。"""
    if settings.LLM_CHANNEL != LLM_CHANNEL_OPENCODE_GO:
        return False
    ocr_base_url = _normalize_base_url(settings.OCR_BASE_URL)
    if not ocr_base_url:
        return True
    return ocr_base_url == _normalize_base_url(
        settings.OPENAI_BASE_URL
    )


def _wrap_ocr_client(client: LLMClient) -> ModelOcr:
    """用配置好的客户端构造 OCR 处理器。"""
    return ModelOcr(
        client=client,
        timeout_seconds=settings.ARTEMIS_WEB_OCR_TIMEOUT_SECONDS,
    )


def _build_independent_ocr_handler(
    *,
    base_url: str | None,
) -> ModelOcr | None:
    """构造显式独立 OCR 供应商的处理器，不附加渠道会话标头。"""
    api_key = settings.OCR_API_KEY or settings.OPENAI_API_KEY
    if not resolve_secret_value(api_key):
        return None
    client = OpenAIChannel(
        api_key=api_key,
        base_url=base_url,
        model=settings.OCR_MODEL or settings.OPENAI_MODEL,
        temperature=settings.OCR_TEMPERATURE,
        timeout=settings.ARTEMIS_WEB_OCR_TIMEOUT_SECONDS,
    ).create_client()
    return _wrap_ocr_client(client)


def build_ocr_handler(*, session_id: str | None = None) -> ModelOcr | None:
    """按配置创建 OCR 处理器；缺少密钥时返回 None。

    ``openai`` 渠道保持现有逻辑：``OCR_*`` 留空时回退到 ``OPENAI_*``，
    不附加任何自定义请求头。

    ``opencode_go`` 渠道下，OCR 走共用 ``OPENAI_*`` 网关时优先复用任务
    :paramref:`session_id`（未传入时生成新的 UUID v4），以保证与主请求
    使用同一 ``x-opencode-session``；显式配置其它独立供应商地址时按其
    配置创建客户端。
    """
    if settings.LLM_CHANNEL == LLM_CHANNEL_OPENCODE_GO:
        if not _uses_opencode_go_gateway():
            return _build_independent_ocr_handler(
                base_url=settings.OCR_BASE_URL,
            )
        api_key = settings.OCR_API_KEY or settings.OPENAI_API_KEY
        if not resolve_secret_value(api_key):
            return None
        channel = OpenCodeGoChannel(
            api_key=api_key,
            base_url=settings.OCR_BASE_URL or settings.OPENAI_BASE_URL,
            model=settings.OCR_MODEL or settings.OPENAI_MODEL,
            temperature=settings.OCR_TEMPERATURE,
            timeout=settings.ARTEMIS_WEB_OCR_TIMEOUT_SECONDS,
            session_id=session_id,
        )
        return _wrap_ocr_client(channel.create_client())
    return _build_independent_ocr_handler(
        base_url=settings.OCR_BASE_URL or settings.OPENAI_BASE_URL,
    )
