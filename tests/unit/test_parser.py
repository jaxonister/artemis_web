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


def test_extract_json_takes_last_object_from_reasoning() -> None:
    """模型先输出思考/试错 JSON 时，应取最后一个正式动作。"""
    text = (
        '{"action": "type", "ref": "e10", "text": "Playwright"}\n'
        "Wait, only one JSON object per response.\n"
        "Use batch instead.\n"
        '{"action": "batch", "steps": ['
        '{"action": "type", "ref": "e10", "text": "Playwright"},'
        '{"action": "press_key", "key": "Enter", "ref": "e10"}'
        "]}"
    )
    result = extract_json(text)
    assert result["action"] == "batch"
    assert len(result["steps"]) == 2


def test_extract_json_ignores_braces_inside_strings() -> None:
    """字符串里的花括号不应影响对象扫描。"""
    text = '说明 {"action": "fill", "ref": "e1", "text": "a{b}c"} 完成'
    assert extract_json(text) == {
        "action": "fill",
        "ref": "e1",
        "text": "a{b}c",
    }


def test_extract_json_array_is_rejected() -> None:
    """顶层数组不是合法动作对象。"""
    with pytest.raises(ActionParseError):
        extract_json('[{"action": "finish"}]')


def test_extract_json_invalid_raises() -> None:
    """无法解析时应抛 ActionParseError。"""
    with pytest.raises(ActionParseError):
        extract_json("完全没有 JSON")
