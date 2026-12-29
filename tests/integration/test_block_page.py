"""反爬页面快速失败集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType, TaskStatus
from artemis_web.perception.custom_js import CustomJsError


class ExplodingLlm:
    """命中反爬页时不应调用模型。"""

    async def complete_json(self, **kwargs) -> dict:
        raise AssertionError("反爬页面不应请求模型")


@pytest.mark.asyncio
async def test_block_page_fails_without_llm(driver, monkeypatch) -> None:
    """检测到安全验证页时应直接失败，并记录专门错误码。"""
    monkeypatch.setattr(
        settings,
        "ARTEMIS_WEB_BLOCK_PAGE_DETECTION",
        True,
    )
    await driver.page.set_content(
        """
        <html>
          <head><title>百度一下，你就知道</title></head>
          <body>
            <div>Baidu Security Verification</div>
            <div>Verification failed, please try again</div>
          </body>
        </html>
        """
    )
    runner = FlashRunner(
        driver=driver,
        llm=ExplodingLlm(),
    )
    result = await runner.run(goal="打开百度并搜索")
    assert result.status is TaskStatus.FAILED
    assert result.error == ErrorType.ANTI_BOT_BLOCKED.value
    assert result.steps == 1
    assert "安全验证" in result.summary
    assert len(runner.transcript.steps) == 1


class BrokenSnapshotExtractor:
    """模拟导航竞争导致上下文销毁的自定义 JS 提取器。"""

    sha256 = "broken"

    async def extract(self, page, *, deadline=None):
        raise CustomJsError(
            code="context_destroyed",
            detail="Execution context was destroyed",
        )


@pytest.mark.asyncio
async def test_snapshot_context_failure_on_block_page_maps_to_block_page(
    driver,
    monkeypatch,
) -> None:
    """快照因上下文销毁失败时，验证页应识别为 block_page 而非普通失败。"""
    await driver.page.set_content(
        """
        <html>
          <head><title>百度安全验证</title></head>
          <body>
            <div>Baidu Security Verification</div>
          </body>
        </html>
        """
    )
    monkeypatch.setattr(
        driver,
        "_custom_js_extractor",
        BrokenSnapshotExtractor(),
    )
    runner = FlashRunner(
        driver=driver,
        llm=ExplodingLlm(),
        max_steps=2,
    )
    result = await runner.run(goal="打开验证页")
    assert result.status is TaskStatus.FAILED
    assert result.error == ErrorType.ANTI_BOT_BLOCKED.value
    assert "安全验证" in result.summary
    assert runner.transcript.steps
    assert runner.transcript.steps[-1].action["action"] == "block_page"
