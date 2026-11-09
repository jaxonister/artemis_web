"""LLM 输出解析器单元测试。"""

import pytest

from artemis_web.llm.parser import ActionParseError, extract_json


def test_extract_json_from_plain_text() -> None:
    """应能从纯 JSON 文本中提取对象。"""
    assert extract_json('{"action": "finish"}') == {"action": "finish"}


def test_extract_json_from_markdown_fence() -> None:
    """应能从 Markdown 代码块中提取对象。"""
    text = '思考过程\n```json\n{"action": "finish", "status": "success"}\n```'
    assert extract_json(text) == {"action": "finish", "status": "success"}


def test_extract_json_with_surrounding_text() -> None:
    """应能从夹杂说明文字的文本中提取对象。"""
    text = '好的，结果如下：{"action": "wait", "seconds": 1} 谢谢'
    assert extract_json(text) == {"action": "wait", "seconds": 1}


def test_extract_json_invalid_raises() -> None:
    """无法解析时应抛 ActionParseError。"""
    with pytest.raises(ActionParseError):
        extract_json("完全没有 JSON")
