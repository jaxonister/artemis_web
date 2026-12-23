"""反爬页面快速失败集成测试。"""

import pytest

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.config.settings import settings
from artemis_web.constants import ErrorType, TaskStatus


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
