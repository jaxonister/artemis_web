"""多模态 LLM 客户端单元测试。"""

from types import SimpleNamespace

import pytest

from artemis_web.llm.client import LLMClient


class _FakeCompletions:
    def __init__(self) -> None:
        self.captured: dict = {}

    async def create(self, **kwargs):
        self.captured.update(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(
                        content=(
                            '{"action": "finish", "status": '
                            '"success", "summary": "ok"}'
                        )
                    )
                )
            ],
            usage=SimpleNamespace(
                prompt_tokens=1,
                completion_tokens=1,
                total_tokens=2,
            ),
        )


@pytest.mark.asyncio
async def test_client_builds_multimodal_content() -> None:
    """有图片时应构造 OpenAI 兼容多模态消息。"""
    client = LLMClient(api_key="test", base_url=None, model="m")
    fake = _FakeCompletions()
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=fake)
    )
    result = await client.complete_json(
        system="s",
        user="u",
        images=["abc"],
    )
    assert result["action"] == "finish"
    content = fake.captured["messages"][1]["content"]
    assert content[0]["type"] == "text"
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == (
        "data:image/jpeg;base64,abc"
    )


@pytest.mark.asyncio
async def test_client_without_images_uses_text() -> None:
    """没有图片时保持纯文本 content。"""
    client = LLMClient(api_key="test", base_url=None, model="m")
    fake = _FakeCompletions()
    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=fake)
    )
    await client.complete_json(system="s", user="u")
    assert fake.captured["messages"][1]["content"] == "u"
