"""LLM 输出解析工具。"""

import json
import re

_JSON_FENCE_PATTERN = re.compile(
    r"```(?:json)?\s*(.*?)```",
    re.DOTALL | re.IGNORECASE,
)


class ActionParseError(Exception):
    """LLM 输出无法解析为动作时抛出。

    ``category`` 用于解析熔断统计（例如 ``click:ref:missing``）。
    """

    def __init__(self, message: str, *, category: str = "") -> None:
        super().__init__(message)
        self.category = category or message[:80]


def extract_json(text: str) -> dict:
    """从模型输出中提取 JSON 对象。

    支持纯 JSON、Markdown 代码块、夹杂说明文字，以及模型先输出
    思考过程或试错 JSON、最后再输出正式动作的情况；多个候选项时
    取最后一个可解析的 JSON 对象。

    :param text: 模型原始输出。
    :return: 解析出的字典。
    :raises ActionParseError: 无法解析出对象时。
    """
    if not isinstance(text, str) or not text.strip():
        raise ActionParseError("模型输出为空")

    candidates: list[str] = []
    fence_match = _JSON_FENCE_PATTERN.search(text)
    if fence_match:
        candidates.append(fence_match.group(1).strip())
    candidates.append(text.strip())

    for candidate in candidates:
        data = _try_load(candidate)
        if isinstance(data, dict):
            return data
        if isinstance(data, list):
            raise ActionParseError(
                f"期望 JSON 对象，实际为 {type(data).__name__}"
            )

    saw_json = False
    for candidate in candidates:
        for json_text in reversed(_iter_top_level_objects(candidate)):
            saw_json = True
            data = _try_load(json_text)
            if isinstance(data, dict):
                return data
    if not saw_json:
        raise ActionParseError("模型输出中未找到 JSON 对象")
    raise ActionParseError("模型输出中的 JSON 无法解析")


def _iter_top_level_objects(text: str) -> list[str]:
    """扫描文本中的顶层 ``{...}`` 对象，忽略字符串内的花括号。

    :param text: 待扫描文本。
    :return: 按出现顺序返回的顶层 JSON 对象文本。
    """
    objects: list[str] = []
    stack: list[int] = []
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            continue
        if char == "{":
            stack.append(index)
            continue
        if char == "}" and stack:
            start = stack.pop()
            if not stack:
                objects.append(text[start : index + 1])
    return objects


def _try_load(text: str) -> object | None:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return None
