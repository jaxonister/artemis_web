"""结构化动作 Schema 单元测试。"""

import pytest

from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import (
    AssertAction,
    BatchAction,
    CheckAction,
    ClickAction,
    ClickXYAction,
    DismissOverlaysAction,
    FillAction,
    FinishAction,
    NavigateAction,
    OcrAction,
    PressKeyAction,
    ReadAction,
    RequestHumanAction,
    ScrollAction,
    SelectAction,
    SolveCaptchaAction,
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


def test_parse_click_with_dialog_text() -> None:
    """点击动作应支持 prompt 输入文本。"""
    action = parse_action(
        {
            "action": "click",
            "ref": "e1",
            "dialog_text": "Artemis",
        }
    )
    assert isinstance(action, ClickAction)
    assert action.dialog_text == "Artemis"


def test_parse_check_without_checked_defaults_true() -> None:
    """check 省略 checked 时默认勾选。"""
    action = parse_action({"action": "check", "ref": "e1"})
    assert isinstance(action, CheckAction)
    assert action.checked is True


def test_parse_read_table_and_frame() -> None:
    """读取动作应支持表格与 frame_index。"""
    action = parse_action(
        {"action": "read", "kind": "table", "frame_index": 1}
    )
    assert isinstance(action, ReadAction)
    assert action.kind == "table"
    assert action.frame_index == 1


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


def test_parse_batch_action() -> None:
    """批量动作应解析为强类型子步骤。"""
    action = parse_action(
        {
            "action": "batch",
            "steps": [
                {"action": "fill", "ref": "e1", "text": "admin"},
                {"action": "check", "ref": "e2", "checked": True},
                {"action": "click", "ref": "e3"},
            ],
        }
    )
    assert isinstance(action, BatchAction)
    assert len(action.steps) == 3
    assert isinstance(action.steps[0], FillAction)
    assert isinstance(action.steps[1], CheckAction)
    assert isinstance(action.steps[2], ClickAction)


def test_batch_rejects_navigation_step() -> None:
    """批量动作不允许嵌套导航等非确定子动作。"""
    with pytest.raises(ActionParseError):
        parse_action(
            {
                "action": "batch",
                "steps": [
                    {"action": "navigate", "url": "https://x.test"}
                ],
            }
        )


def test_parse_dismiss_overlays_action() -> None:
    """应解析关闭弹窗动作。"""
    action = parse_action({"action": "dismiss_overlays", "max_count": 3})
    assert isinstance(action, DismissOverlaysAction)
    assert action.max_count == 3


def test_parse_ocr_actions() -> None:
    """应解析 OCR 与识别填入动作。"""
    ocr = parse_action({"action": "ocr", "ref": "e5"})
    assert isinstance(ocr, OcrAction)
    assert ocr.ref == "e5"

    captcha = parse_action(
        {"action": "solve_captcha", "input_ref": "e3"}
    )
    assert isinstance(captcha, SolveCaptchaAction)
    assert captcha.input_ref == "e3"


def test_parse_action_accepts_optional_memory() -> None:
    """动作应接受顶层可选 memory 字段，且不进入动作序列化。"""
    action = parse_action(
        {
            "action": "fill",
            "ref": "e1",
            "text": "嵌入式",
            "memory": "已填写需求名称，尚未提交",
        }
    )
    assert isinstance(action, FillAction)
    assert action.memory == "已填写需求名称，尚未提交"
    dumped = action.model_dump()
    assert "memory" not in dumped
    assert dumped["text"] == "嵌入式"
