"""OCR 模型单元测试。"""

import pytest

from artemis_web.perception.ocr import (
    ModelOcr,
    OcrError,
    sanitize_captcha,
)


class FakeTextClient:
    """返回固定文本的假 LLM 客户端。"""

    def __init__(
        self,
        text: str,
        *,
        vision_fallback: bool = False,
    ) -> None:
        self.text = text
        self.vision_fallback = vision_fallback

    async def complete_text(self, **kwargs) -> str:
        return self.text


@pytest.mark.asyncio
async def test_ocr_cleans_code_fence_and_prefix() -> None:
    """应清理代码块、前缀与空白。"""
    ocr = ModelOcr(
        client=FakeTextClient(
            "```\n图片中的文字是：ABCD\n```"
        )
    )
    assert await ocr.recognize("image") == "ABCD"


@pytest.mark.asyncio
async def test_ocr_refusal_is_reported() -> None:
    """模型拒绝时应返回 ocr_refused。"""
    ocr = ModelOcr(
        client=FakeTextClient("抱歉，我无法识别这张图片")
    )
    with pytest.raises(OcrError) as exc_info:
        await ocr.recognize("image")
    assert exc_info.value.code == "ocr_refused"


@pytest.mark.asyncio
async def test_ocr_empty_result_is_reported() -> None:
    """空文本应返回 ocr_empty。"""
    ocr = ModelOcr(client=FakeTextClient("   "))
    with pytest.raises(OcrError) as exc_info:
        await ocr.recognize("image")
    assert exc_info.value.code == "ocr_empty"


@pytest.mark.asyncio
async def test_ocr_unsupported_image_input() -> None:
    """模型不支持图片时应返回 ocr_unsupported。"""
    ocr = ModelOcr(
        client=FakeTextClient("text", vision_fallback=True)
    )
    with pytest.raises(OcrError) as exc_info:
        await ocr.recognize("image")
    assert exc_info.value.code == "ocr_unsupported"


def test_sanitize_captcha_keeps_first_line_without_spaces() -> None:
    """验证码只保留首行并去除空白。"""
    assert sanitize_captcha("A B C\n说明") == "ABC"


@pytest.mark.asyncio
async def test_ocr_no_image_marker_is_reported() -> None:
    """模型回复未收到图片时应返回 ocr_no_image。"""
    ocr = ModelOcr(
        client=FakeTextClient(
            "没有收到图片，请上传需要识别的图片。"
        )
    )
    with pytest.raises(OcrError) as exc_info:
        await ocr.recognize("image")
    assert exc_info.value.code == "ocr_no_image"
