"""执行报告单元测试。"""

import json
from pathlib import Path

from artemis_web.reporting import write_reports
from artemis_web.reporting.html import render_html
from artemis_web.reporting.markdown import (
    render_markdown,
    render_output_markdown_from_data,
)


def test_markdown_report_contains_steps() -> None:
    """Markdown 报告应包含任务信息与步骤。"""
    status = {"task_id": "t1", "status": "success", "goal": "登录"}
    steps = [
        {
            "index": 1,
            "action": {"action": "click", "ref": "e1"},
            "result": {"status": "ok"},
        }
    ]
    text = render_markdown(status=status, steps=steps)
    assert "# 任务报告" in text
    assert "登录" in text
    assert "click" in text


def test_html_report_contains_task_id() -> None:
    """HTML 报告应包含任务 ID。"""
    status = {"task_id": "t1", "status": "success", "goal": "登录"}
    html = render_html(status=status, steps=[])
    assert "t1" in html
    assert "任务报告" in html


def test_output_markdown_matches_artemis_sections() -> None:
    """ARTEMIS 式报告应包含 Status/Evidence/Ledger 等区块。"""
    status = {
        "task_id": "t1",
        "status": "success",
        "goal": "登录",
        "model": "gpt-4o-mini",
        "browser_engine": "chromium",
        "headless": True,
        "duration_ms": 1200,
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
    }
    steps = [
        {
            "index": 1,
            "action": {
                "action": "assert",
                "kind": "url_contains",
                "value": "/dashboard",
            },
            "result": {"status": "ok", "message": "断言通过"},
            "assertion": {
                "kind": "url_contains",
                "expected": "/dashboard",
                "actual": "https://x/dashboard",
                "status": "passed",
            },
            "perception": {"extracted_count": 3},
            "after_url": "https://x/dashboard",
            "duration_ms": 100,
        }
    ]
    text = render_output_markdown_from_data(status=status, steps=steps)
    for section in (
        "## Status",
        "## Evidence",
        "## Explanation",
        "## Verification Ledger",
        "## Test Summary",
        "## Environment",
        "## Artifacts",
    ):
        assert section in text
    assert "passed: 1" in text
    assert "/dashboard" in text


def test_report_includes_alerts(tmp_path: Path) -> None:
    """报告应包含页面提示区块。"""
    status = {"task_id": "t1", "status": "failed", "goal": "登录"}
    steps = [
        {
            "index": 1,
            "action": {"action": "click"},
            "result": {"status": "error", "message": "登录失败"},
            "alerts": [
                {
                    "text": "用户名或密码错误",
                    "level": "error",
                    "selector": ".alert-error",
                }
            ],
        }
    ]
    (tmp_path / "status.json").write_text(
        json.dumps(status),
        encoding="utf-8",
    )
    (tmp_path / "trace.json").write_text(
        json.dumps(steps, ensure_ascii=False),
        encoding="utf-8",
    )
    write_reports(tmp_path)
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "页面提示" in text
    assert "用户名或密码错误" in text


def test_write_reports_creates_files(tmp_path: Path) -> None:
    """应把报告写入任务目录。"""
    (tmp_path / "status.json").write_text(
        json.dumps({"task_id": "t1", "status": "success", "goal": "登录"}),
        encoding="utf-8",
    )
    (tmp_path / "trace.json").write_text("[]", encoding="utf-8")
    markdown_path, html_path = write_reports(tmp_path)
    assert markdown_path.exists()
    assert html_path.exists()
    assert (tmp_path / "notes" / "output.md").exists()
    assert (tmp_path / "report.json").exists()
    report_json = json.loads(
        (tmp_path / "report.json").read_text(encoding="utf-8")
    )
    assert report_json["status_label"] == "SUCCESS"

