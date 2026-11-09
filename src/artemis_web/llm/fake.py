"""测试用 Fake LLM 客户端。"""


class FakeLLMClient:
    """按脚本顺序返回预设响应的假客户端。"""

    def __init__(self, *, responses: list[dict] | None = None) -> None:
        self.responses: list[dict] = list(responses or [])
        self.calls: list[tuple[str, str]] = []
        self.image_calls: list[list[str]] = []

    @property
    def usage(self) -> dict[str, int]:
        """Fake 客户端不消耗 token。"""
        return {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        }

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """返回下一条预设响应。

        :param system: 系统提示词（仅记录）。
        :param user: 用户提示词（仅记录）。
        :param images: 可选图片列表（仅记录）。
        :return: 预设的 JSON 字典。
        :raises RuntimeError: 没有更多预设响应时。
        """
        self.calls.append((system, user))
        self.image_calls.append(list(images or []))
        if not self.responses:
            raise RuntimeError("FakeLLMClient 没有更多预设响应")
        return self.responses.pop(0)
