"""P0/P1 新增动作的 Schema、代码生成、压缩与配置单元测试。"""

import ast
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from artemis_web.codegen.generator import TestCodeGenerator
from artemis_web.config.settings import Settings
from artemis_web.memory.compaction import compact_transcript
from artemis_web.memory.transcript import StepRecord
from artemis_web.llm.prompts import SYSTEM_PROMPT
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import (
    AssertAction,
    BatchAction,
    ClickAction,
    ClickSequenceAction,
    CookieAction,
    DownloadAction,
    DragXYAction,
    KeyDownAction,
    KeyUpAction,
    ReadAction,
    StorageAction,
    ViewportAction,
    WaitAction,
    parse_action,
)
from artemis_web.reporting.labels import action_label


def test_parse_new_actions() -> None:
    """所有新增动作都应可解析。"""
    cases = [
        (
            {"action": "download", "ref": "e1", "filename": "a.xlsx"},
            DownloadAction,
        ),
        (
            {"action": "click", "ref": "e1", "dialog_action": "dismiss"},
            ClickAction,
        ),
        ({"action": "viewport", "width": 390, "height": 844}, ViewportAction),
        (
            {
                "action": "storage",
                "scope": "local",
                "operation": "set",
                "key": "token",
                "value": "abc",
            },
            StorageAction,
        ),
        ({"action": "cookie", "operation": "list"}, CookieAction),
        (
            {
                "action": "drag_xy",
                "from_x": 1,
                "from_y": 2,
                "to_x": 3,
                "to_y": 4,
                "steps": 5,
                "duration_ms": 200,
            },
            DragXYAction,
        ),
        ({"action": "key_down", "key": "Control"}, KeyDownAction),
        ({"action": "key_up", "key": "Control"}, KeyUpAction),
        (
            {
                "action": "wait",
                "kind": "response",
                "value": "/api/orders",
                "status": 200,
                "method": "GET",
            },
            WaitAction,
        ),
        (
            {"action": "assert", "kind": "download_exists", "value": "a.txt"},
            AssertAction,
        ),
        ({"action": "read", "kind": "responses"}, ReadAction),
    ]
    for payload, expected_type in cases:
        action = parse_action(payload)
        assert isinstance(action, expected_type)

    click = parse_action({"action": "click", "ref": "e1"})
    assert click.dialog_action == "accept"
    wait = parse_action({"action": "wait", "kind": "response", "value": "/x"})
    assert wait.status is None and wait.method is None


def test_parse_new_action_validation_errors() -> None:
    """非法字段值应抛 ActionParseError。"""
    bad_payloads = [
        {"action": "viewport", "width": 0, "height": 100},
        {"action": "viewport", "width": 100, "height": -1},
        {
            "action": "drag_xy",
            "from_x": 1,
            "from_y": 2,
            "to_x": 3,
            "to_y": 4,
            "steps": 0,
        },
        {"action": "key_down", "key": "   "},
        {"action": "key_up", "key": ""},
        {"action": "download", "ref": "e1", "timeout_ms": 0},
        {"action": "batch", "steps": [{"action": "click", "ref": "e1", "dialog_action": "x"}]},
    ]
    for payload in bad_payloads:
        with pytest.raises(ActionParseError):
            parse_action(payload)


def test_sequence_and_batch_dialog_action_defaults() -> None:
    """click_sequence 与 batch 的 click 应支持 dialog_action。"""
    sequence = parse_action(
        {
            "action": "click_sequence",
            "steps": [
                {"action": "click", "ref": "e1", "dialog_action": "dismiss"}
            ],
        }
    )
    assert isinstance(sequence, ClickSequenceAction)
    assert sequence.steps[0].dialog_action == "dismiss"

    batch = parse_action(
        {
            "action": "batch",
            "steps": [
                {"action": "click", "ref": "e1", "dialog_text": "ok"}
            ],
        }
    )
    assert isinstance(batch, BatchAction)
    assert batch.steps[0].dialog_action == "accept"


def test_labels_cover_new_actions() -> None:
    """新动作应有中文标签。"""
    labels = {
        "download": "下载",
        "viewport": "设置视口",
        "storage": "存储操作",
        "cookie": "Cookie 操作",
        "drag_xy": "坐标拖拽",
        "key_down": "按下按键",
        "key_up": "抬起按键",
    }
    for action_name, label in labels.items():
        assert action_label(action_name) == label


def test_system_prompt_documents_new_actions() -> None:
    """提示词应说明新动作与关键用法。"""
    for keyword in (
        "download",
        "dialog_action",
        "viewport",
        "storage",
        "cookie",
        "drag_xy",
        "key_down",
        "key_up",
        "response",
        "download_exists",
        "response_status",
        "dialog_message_contains",
        "native_dialogs",
    ):
        assert keyword in SYSTEM_PROMPT


def test_compaction_keeps_new_action_parameters() -> None:
    """历史压缩应保留新动作的关键参数并脱敏敏感值。"""
    steps = [
        StepRecord(
            index=1,
            action={
                "action": "download",
                "ref": "e1",
                "filename": "report.xlsx",
                "timeout_ms": 30000,
            },
            status="ok",
            target={"role": "button", "name": "下载"},
        ),
        StepRecord(
            index=2,
            action={"action": "viewport", "width": 390, "height": 844},
            status="ok",
        ),
        StepRecord(
            index=3,
            action={
                "action": "storage",
                "scope": "local",
                "operation": "set",
                "key": "token",
                "value": "secret-token",
            },
            status="ok",
        ),
        StepRecord(
            index=4,
            action={
                "action": "cookie",
                "operation": "set",
                "name": "sid",
                "value": "secret-cookie",
                "url": "https://x.test",
            },
            status="ok",
        ),
        StepRecord(
            index=5,
            action={
                "action": "drag_xy",
                "from_x": 1,
                "from_y": 2,
                "to_x": 3,
                "to_y": 4,
                "steps": 10,
            },
            status="ok",
        ),
        StepRecord(
            index=6,
            action={"action": "key_down", "key": "Shift"},
            status="ok",
        ),
        StepRecord(
            index=7,
            action={
                "action": "wait",
                "kind": "response",
                "value": "/api/orders",
                "status": 200,
                "method": "GET",
            },
            status="ok",
        ),
        StepRecord(
            index=8,
            action={"action": "click", "ref": "e2", "dialog_action": "dismiss"},
            status="ok",
        ),
        StepRecord(
            index=9,
            action={
                "action": "assert",
                "kind": "response_status",
                "value": "/api/orders",
                "expected": 200,
            },
            status="ok",
        ),
        StepRecord(
            index=10,
            action={"action": "click", "ref": "e3"},
            status="ok",
        ),
    ]
    text = compact_transcript(steps, recent=1)
    assert "report.xlsx" in text
    assert "390x844" in text
    assert "key=token" in text
    assert "secret-token" not in text
    assert "name=sid" in text
    assert "secret-cookie" not in text
    assert "drag_xy" in text and "(1, 2)" in text
    assert "key=Shift" in text
    assert "/api/orders" in text and "status=200" in text
    assert "dialog_action=dismiss" in text
    assert "kind=response_status" in text and "expected=200" in text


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


def test_codegen_supports_new_actions(tmp_path: Path) -> None:
    """新动作应生成合理代码或明确注释，且生成文件可解析。"""
    button = {
        "role": "button",
        "name": "按钮",
        "test_id": "",
        "css_path": "#btn",
    }
    steps = [
        {
            "index": 1,
            "action": {"action": "download", "ref": "e1", "filename": "a.txt"},
            "target": button,
            "result": {"status": "ok"},
        },
        {
            "index": 2,
            "action": {
                "action": "click",
                "ref": "e2",
                "dialog_action": "dismiss",
            },
            "target": button,
            "result": {"status": "ok"},
        },
        {
            "index": 3,
            "action": {
                "action": "click",
                "ref": "e3",
                "dialog_text": "确认",
            },
            "target": button,
            "result": {"status": "ok"},
        },
        {
            "index": 4,
            "action": {"action": "viewport", "width": 390, "height": 844},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 5,
            "action": {
                "action": "storage",
                "scope": "local",
                "operation": "set",
                "key": "token",
                "value": "abc",
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 6,
            "action": {"action": "cookie", "operation": "list"},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 7,
            "action": {
                "action": "cookie",
                "operation": "set",
                "name": "sid",
                "value": "1",
                "url": "http://x.test",
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 8,
            "action": {
                "action": "cookie",
                "operation": "delete",
                "name": "sid",
                "url": "http://x.test",
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 9,
            "action": {
                "action": "drag_xy",
                "from_x": 100,
                "from_y": 200,
                "to_x": 300,
                "to_y": 200,
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 10,
            "action": {"action": "key_down", "key": "Control"},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 11,
            "action": {"action": "key_up", "key": "Control"},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 12,
            "action": {
                "action": "wait",
                "kind": "response",
                "value": "/api/orders",
                "status": 200,
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 13,
            "action": {"action": "read", "kind": "responses"},
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 14,
            "action": {
                "action": "assert",
                "kind": "url_not_contains",
                "value": "error",
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 15,
            "action": {
                "action": "assert",
                "kind": "response_status",
                "value": "/api/orders",
                "expected": 200,
            },
            "target": {},
            "result": {"status": "ok"},
        },
        {
            "index": 16,
            "action": {
                "action": "assert",
                "kind": "download_exists",
                "value": "a.txt",
            },
            "target": {},
            "result": {"status": "ok"},
        },
    ]
    code = _generate(steps, tmp_path)
    ast.parse(code)
    assert "page.expect_download(timeout=30000)" in code
    assert "dialog.dismiss()" in code
    assert "dialog.accept('确认')" in code
    assert "page.set_viewport_size({'width': 390, 'height': 844})" in code
    assert "localStorage.setItem" in code
    assert "context.cookies()" in code
    assert "context.add_cookies" in code
    assert "for cookie in context.cookies" in code
    assert "page.mouse.move(100, 200)" in code
    assert "page.keyboard.down('Control')" in code
    assert "page.keyboard.up('Control')" in code
    assert "wait(kind='response')" in code
    assert "read(kind='responses')" in code
    assert "assert 'error' not in page.url" in code
    assert "响应状态码为 200" in code
    assert "存在下载记录 'a.txt'" in code


def test_settings_viewport_and_storage_state(monkeypatch, tmp_path: Path) -> None:
    """配置应支持视口与登录态路径，并拒绝非法视口。"""
    monkeypatch.setenv("BROWSER_VIEWPORT_WIDTH", "390")
    monkeypatch.setenv("BROWSER_VIEWPORT_HEIGHT", "844")
    monkeypatch.setenv("ARTEMIS_WEB_STORAGE_STATE", str(tmp_path / "in.json"))
    monkeypatch.setenv(
        "ARTEMIS_WEB_SAVE_STORAGE_STATE",
        str(tmp_path / "out.json"),
    )
    monkeypatch.setenv("ARTEMIS_WEB_STORAGE_STATE_EMPTY", "")
    config = Settings(_env_file=None)
    assert config.BROWSER_VIEWPORT_WIDTH == 390
    assert config.BROWSER_VIEWPORT_HEIGHT == 844
    assert config.ARTEMIS_WEB_STORAGE_STATE == tmp_path / "in.json"
    assert config.ARTEMIS_WEB_SAVE_STORAGE_STATE == tmp_path / "out.json"

    monkeypatch.setenv("BROWSER_VIEWPORT_WIDTH", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
