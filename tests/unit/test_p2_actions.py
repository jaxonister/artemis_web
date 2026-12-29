"""P2 新增动作（clipboard / choose / date）的单元测试。"""

import ast
import json
from pathlib import Path

import pytest

from artemis_web.codegen.generator import TestCodeGenerator
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.prompts import SYSTEM_PROMPT
from artemis_web.llm.schemas import (
    ChooseAction,
    ClipboardAction,
    DateAction,
    parse_action,
)
from artemis_web.memory.compaction import compact_transcript
from artemis_web.memory.transcript import StepRecord
from artemis_web.reporting.labels import action_label


def test_parse_clipboard_choose_date_actions() -> None:
    """clipboard/choose/date 动作应可正确解析并带默认值。"""
    clipboard_read = parse_action(
        {"action": "clipboard", "operation": "read"}
    )
    assert isinstance(clipboard_read, ClipboardAction)
    assert clipboard_read.text is None

    clipboard_write = parse_action(
        {
            "action": "clipboard",
            "operation": "write",
            "text": "hello",
        }
    )
    assert isinstance(clipboard_write, ClipboardAction)
    assert clipboard_write.text == "hello"

    choose = parse_action(
        {"action": "choose", "ref": "e10", "option": "上海"}
    )
    assert isinstance(choose, ChooseAction)
    assert choose.exact is False
    assert choose.timeout_ms == 5000
    assert choose.option_ref is None and choose.index is None

    choose_index = parse_action(
        {"action": "choose", "ref": "e10", "index": 0}
    )
    assert choose_index.index == 0

    date = parse_action(
        {"action": "date", "ref": "e12", "value": "2026-12-24"}
    )
    assert isinstance(date, DateAction)
    assert date.timeout_ms == 5000

    datetime_action = parse_action(
        {
            "action": "date",
            "ref": "e12",
            "value": "2026-12-24T10:30",
        }
    )
    assert datetime_action.value == "2026-12-24T10:30"


def test_clipboard_schema_validation_errors() -> None:
    """clipboard 字段校验应拒绝非法组合。"""
    bad_payloads = [
        {"action": "clipboard", "operation": "write"},
        {"action": "clipboard", "operation": "read", "text": "x"},
        {"action": "clipboard", "operation": "clear"},
        {"action": "clipboard"},
    ]
    for payload in bad_payloads:
        with pytest.raises(ActionParseError):
            parse_action(payload)


def test_choose_schema_validation_errors() -> None:
    """choose 必须且只能提供 option / option_ref / index 之一。"""
    bad_payloads = [
        {"action": "choose", "ref": "e10"},
        {
            "action": "choose",
            "ref": "e10",
            "option": "上海",
            "index": 1,
        },
        {
            "action": "choose",
            "ref": "e10",
            "option": "上海",
            "option_ref": "e15",
        },
        {
            "action": "choose",
            "ref": "e10",
            "option_ref": "e15",
            "index": 0,
        },
        {"action": "choose", "ref": "", "option": "上海"},
        {"action": "choose", "ref": "  ", "option": "上海"},
        {"action": "choose", "ref": "e10", "option": "   "},
        {"action": "choose", "ref": "e10", "option_ref": "  "},
        {"action": "choose", "ref": "e10", "index": -1},
        {"action": "choose", "ref": "e10", "index": 1, "timeout_ms": 0},
    ]
    for payload in bad_payloads:
        with pytest.raises(ActionParseError):
            parse_action(payload)


def test_date_schema_validation_errors() -> None:
    """date 应校验日期格式与真实日历日期。"""
    bad_payloads = [
        {"action": "date", "ref": "e12", "value": "2026/12/24"},
        {"action": "date", "ref": "e12", "value": "2026-13-01"},
        {"action": "date", "ref": "e12", "value": "2026-02-30"},
        {"action": "date", "ref": "e12", "value": "2026-1-1"},
        {"action": "date", "ref": "e12", "value": "2026-12-24T25:00"},
        {"action": "date", "ref": "e12", "value": "2026-12-24T10:60"},
        {"action": "date", "ref": "e12", "value": "2026-12-24T10:30:00"},
        {"action": "date", "ref": "e12", "value": "2026-12-24 10:30"},
        {"action": "date", "ref": "e12", "value": ""},
        {"action": "date", "ref": "", "value": "2026-12-24"},
        {"action": "date", "ref": "e12", "value": "2026-12-24", "timeout_ms": 0},
    ]
    for payload in bad_payloads:
        with pytest.raises(ActionParseError):
            parse_action(payload)


def test_labels_cover_p2_actions() -> None:
    """P2 动作应有中文标签。"""
    assert action_label("clipboard") == "剪贴板操作"
    assert action_label("choose") == "自定义下拉选择"
    assert action_label("date") == "日期选择"


def test_system_prompt_documents_p2_actions() -> None:
    """提示词应说明 clipboard/choose/date 用法。"""
    for keyword in (
        "clipboard",
        "choose",
        "option_ref",
        "exact",
        "date",
        "YYYY-MM-DD",
        "YYYY-MM-DDTHH:mm",
        "data-date",
    ):
        assert keyword in SYSTEM_PROMPT


def test_compaction_keeps_p2_action_parameters() -> None:
    """历史压缩应保留 P2 动作关键参数并脱敏剪贴板写入内容。"""
    steps = [
        StepRecord(
            index=1,
            action={
                "action": "clipboard",
                "operation": "write",
                "text": "secret-clipboard",
            },
            status="ok",
        ),
        StepRecord(
            index=2,
            action={"action": "clipboard", "operation": "read"},
            status="ok",
            message="读取结果：secret-clipboard",
        ),
        StepRecord(
            index=3,
            action={
                "action": "choose",
                "ref": "e10",
                "option": "上海",
                "exact": True,
            },
            status="ok",
            target={"role": "combobox", "name": "城市选择"},
        ),
        StepRecord(
            index=4,
            action={
                "action": "choose",
                "ref": "e10",
                "option_ref": "e15",
            },
            status="ok",
            target={"role": "combobox", "name": "城市选择"},
        ),
        StepRecord(
            index=5,
            action={"action": "choose", "ref": "e10", "index": 1},
            status="ok",
            target={"role": "combobox", "name": "城市选择"},
        ),
        StepRecord(
            index=6,
            action={"action": "date", "ref": "e12", "value": "2026-12-24"},
            status="ok",
            target={"role": "button", "name": "自定义日期"},
        ),
        StepRecord(
            index=7,
            action={"action": "click", "ref": "e3"},
            status="ok",
        ),
    ]
    text = compact_transcript(steps, recent=1)
    assert "clipboard" in text
    assert "operation=write" in text
    assert 'text="***"' in text
    assert "text_len=16" in text
    assert "secret-clipboard" not in text
    assert 'option="上海"' in text
    assert "exact=true" in text
    assert "option_ref=e15" in text
    assert "index=1" in text
    assert 'value="2026-12-24"' in text
    # 最近一步保留完整动作 JSON
    assert '"action": "click"' in text


def _generate(steps: list[dict], tmp_path: Path) -> str:
    trace_dir = tmp_path / "trace"
    trace_dir.mkdir(parents=True, exist_ok=True)
    (trace_dir / "status.json").write_text(
        json.dumps({"task_id": "t", "goal": "g", "status": "success"}),
        encoding="utf-8",
    )
    (trace_dir / "trace.json").write_text(
        json.dumps(steps, ensure_ascii=False),
        encoding="utf-8",
    )
    return TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_generated",
    ).generate()


def test_codegen_supports_p2_actions(tmp_path: Path) -> None:
    """P2 动作应生成合理代码或明确注释，且生成文件可解析。"""
    button = {
        "role": "button",
        "name": "自定义日期",
        "test_id": "",
        "css_path": "#custom-trigger",
    }
    native_date = {
        "role": "textbox",
        "name": "原生日期",
        "tag": "input",
        "type": "date",
        "test_id": "",
        "css_path": "#native-date",
    }
    option = {
        "role": "option",
        "name": "上海",
        "test_id": "",
        "css_path": "#opt-shanghai",
    }
    steps = [
        {
            "index": 1,
            "action": {
                "action": "clipboard",
                "operation": "write",
                "text": "hello",
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 2,
            "action": {"action": "clipboard", "operation": "read"},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 3,
            "action": {
                "action": "choose",
                "ref": "e1",
                "option": "上海",
                "exact": True,
            },
            "target": button,
            "result": {"status": "ok"},
        },
        {
            "index": 4,
            "action": {
                "action": "choose",
                "ref": "e1",
                "index": 1,
            },
            "target": button,
            "result": {"status": "ok"},
        },
        {
            "index": 5,
            "action": {
                "action": "choose",
                "ref": "e1",
                "option_ref": "e2",
            },
            "target": button,
            "targets": [option],
            "result": {"status": "ok"},
        },
        {
            "index": 6,
            "action": {
                "action": "date",
                "ref": "e1",
                "value": "2026-12-24",
            },
            "target": native_date,
            "result": {"status": "ok"},
        },
        {
            "index": 7,
            "action": {
                "action": "date",
                "ref": "e2",
                "value": "2026-12-24",
            },
            "target": button,
            "result": {"status": "ok"},
        },
    ]
    code = _generate(steps, tmp_path)
    ast.parse(code)
    assert "clipboard-write" in code
    assert "clipboard-read" in code
    assert "navigator.clipboard.writeText" in code
    assert "navigator.clipboard.readText" in code
    assert "get_by_role('option', name='上海', exact=True)" in code
    assert "get_by_role('option').nth(1).click()" in code
    assert "#opt-shanghai" in code or "上海" in code
    assert ".fill('2026-12-24')" in code
    assert "page.locator('[data-date=\"2026-12-24\"]').first.click()" in code
