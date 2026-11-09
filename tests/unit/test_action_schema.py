"""结构化动作 Schema 单元测试。"""

import pytest

from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import (
    AssertAction,
    CheckAction,
    ClickAction,
    ClickXYAction,
    FillAction,
    FinishAction,
    NavigateAction,
    PressKeyAction,
    RequestHumanAction,
    ScrollAction,
    SelectAction,
    WaitAction,
    parse_action,
)


def test_parse_click_action() -> None:
    """应解析出点击动作。"""
    action = parse_action(
        {"action": "click", "ref": "e1", "reason": "点登录"}
    )
    assert isinstance(action, ClickAction)
    assert action.ref == "e1"
    assert action.reason == "点登录"


def test_parse_finish_action() -> None:
    """应解析出结束动作。"""
    action = parse_action(
        {"action": "finish", "status": "success", "summary": "完成"}
    )
    assert isinstance(action, FinishAction)
    assert action.status == "success"
    assert action.summary == "完成"


def test_parse_all_action_types() -> None:
    """所有动作类型都应可解析。"""
    cases = [
        ({"action": "fill", "ref": "e1", "text": "x"}, FillAction),
        ({"action": "navigate", "url": "https://x.test"}, NavigateAction),
        ({"action": "press_key", "key": "Enter"}, PressKeyAction),
        ({"action": "scroll", "direction": "down"}, ScrollAction),
        ({"action": "select", "ref": "e1", "value": "a"}, SelectAction),
        ({"action": "check", "ref": "e1", "checked": True}, CheckAction),
        ({"action": "assert", "kind": "url_contains", "value": "/x"}, AssertAction),
        ({"action": "wait", "seconds": 0.1}, WaitAction),
        ({"action": "click_xy", "x": 10, "y": 20}, ClickXYAction),
        ({"action": "request_human", "message": "请处理验证码"}, RequestHumanAction),
    ]
    for payload, expected_type in cases:
        assert isinstance(parse_action(payload), expected_type)


def test_parse_invalid_action_raises() -> None:
    """未知动作类型应抛 ActionParseError。"""
    with pytest.raises(ActionParseError):
        parse_action({"action": "teleport"})


def test_parse_click_without_ref_raises() -> None:
    """点击动作缺少 ref 应失败。"""
    with pytest.raises(ActionParseError):
        parse_action({"action": "click"})


def test_action_rejects_extra_fields() -> None:
    """动作 Schema 不应接受未声明字段。"""
    with pytest.raises(ActionParseError):
        parse_action({"action": "click", "ref": "e1", "evil": True})
