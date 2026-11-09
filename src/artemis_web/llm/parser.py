"""LLM 输出解析工具。"""

import json
import re

_JSON_FENCE_PATTERN = re.compile(
    r"```(?:json)?\s*(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


class ActionParseError(Exception):
    """LLM 输出无法解析为动作时抛出。"""


def extract_json(text: str) -> dict:
    """从模型输出中提取 JSON 对象。

    支持纯 JSON、Markdown 代码块以及夹杂说明文字的 JSON。

    :param text: 模型原始输出。
    :return: 解析出的字典。
    :raises ActionParseError: 无法解析出对象时。
    """
    if not isinstance(text, str) or not text.strip():
        raise ActionParseError("模型输出为空")

    fence_match = _JSON_FENCE_PATTERN.search(text)
    candidate = fence_match.group(1) if fence_match else text
    candidate = candidate.strip()

    data = _try_load(candidate)
    if data is None:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start < 0 or end <= start:
            raise ActionParseError("模型输出中未找到 JSON 对象")
        data = _try_load(candidate[start : end + 1])
        if data is None:
            raise ActionParseError("模型输出中的 JSON 无法解析")

    if not isinstance(data, dict):
        raise ActionParseError(f"期望 JSON 对象，实际为 {type(data).__name__}")
    return data


def _try_load(text: str) -> object | None:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None
