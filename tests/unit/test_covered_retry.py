"""点击被遮挡后的自动重试单元测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import ErrorType
from artemis_web.drivers.types import ActionError, PageSnapshot
from artemis_web.llm.schemas import ClickAction


class FakeDriver:
    """记录弹窗关闭调用的假驱动。"""

    def __init__(self) -> None:
        self.dismissed = 0

    async def dismiss_overlays(self, *, max_count: int = 5) -> list[dict]:
        self.dismissed += 1
        return [{"text": "广告弹窗"}]


class FakeLlm:
    """本测试不请求模型。"""


class NoopOcr:
    """避免构造真实 OCR 处理器。"""

    async def recognize(self, image_base64: str) -> str:
        return ""


@pytest.mark.asyncio
async def test_covered_click_retries_after_dismiss(monkeypatch) -> None:
    """点击被遮挡时应关闭弹窗后重试一次。"""
    driver = FakeDriver()
    runner = FlashRunner(
        driver=driver,  # type: ignore[arg-type]
        llm=FakeLlm(),  # type: ignore[arg-type]
        ocr_handler=NoopOcr(),
    )
    calls = {"count": 0}

    async def fake_execute(*, action, snapshot) -> str:
        calls["count"] += 1
        if calls["count"] == 1:
            raise ActionError(
                error_type=ErrorType.COVERED,
                message="目标被弹窗遮挡",
            )
        return "点击成功"

    monkeypatch.setattr(runner, "_execute", fake_execute)
    message = await runner._execute_with_overlay_retry(
        action=ClickAction(ref="e1"),
        snapshot=PageSnapshot(url="https://example.com", title="示例"),
    )
    assert message == "点击成功；已关闭 1 个弹窗后重试"
    assert calls["count"] == 2
    assert driver.dismissed == 1


@pytest.mark.asyncio
async def test_non_covered_error_does_not_dismiss(monkeypatch) -> None:
    """非遮挡错误不应触发弹窗关闭。"""
    driver = FakeDriver()
    runner = FlashRunner(
        driver=driver,  # type: ignore[arg-type]
        llm=FakeLlm(),  # type: ignore[arg-type]
        ocr_handler=NoopOcr(),
    )

    async def fake_execute(*, action, snapshot) -> str:
        raise ActionError(
            error_type=ErrorType.NOT_FOUND,
            message="找不到元素",
        )

    monkeypatch.setattr(runner, "_execute", fake_execute)
    with pytest.raises(ActionError):
        await runner._execute_with_overlay_retry(
            action=ClickAction(ref="e1"),
            snapshot=PageSnapshot(url="https://example.com", title="示例"),
        )
    assert driver.dismissed == 0
