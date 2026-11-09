"""Fake LLM 客户端单元测试。"""

import pytest

from artemis_web.llm.fake import FakeLLMClient


@pytest.mark.asyncio
async def test_fake_llm_returns_scripted_responses() -> None:
    """应按顺序返回预设响应。"""
    fake = FakeLLMClient(
        responses=[
            {"action": "finish", "status": "success", "summary": "ok"},
        ]
    )
    result = await fake.complete_json(system="s", user="u")
    assert result["action"] == "finish"


@pytest.mark.asyncio
async def test_fake_llm_records_calls() -> None:
    """应记录每次调用的提示词。"""
    fake = FakeLLMClient(responses=[{"action": "wait", "seconds": 0.1}])
    await fake.complete_json(system="sys", user="usr")
    assert fake.calls == [("sys", "usr")]


@pytest.mark.asyncio
async def test_fake_llm_raises_when_exhausted() -> None:
    """没有更多响应时应报错。"""
    fake = FakeLLMClient(responses=[])
    with pytest.raises(RuntimeError):
        await fake.complete_json(system="s", user="u")
