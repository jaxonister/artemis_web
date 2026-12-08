"""端到端集成测试：任务 → trace → 报告 → 代码生成。"""

import subprocess
import sys
from pathlib import Path

import pytest

from artemis_web.codegen.generator import TestCodeGenerator, write_test_file
from artemis_web.constants import TaskStatus
from artemis_web.runtime.task_registry import TaskRegistry
from artemis_web.trace.store import TraceStore

FIXTURES = Path(__file__).parents[1] / "fixtures" / "demo_site"


@pytest.mark.asyncio
async def test_end_to_end_run_trace_report_and_codegen(
    tmp_path: Path,
    fake_llm,
) -> None:
    """完整闭环应产出 trace、报告与测试代码。"""
    fake_llm.responses = [
        {"action": "navigate", "url": (FIXTURES / "login.html").as_uri()},
        {"action": "fill", "ref": "e1", "text": "admin"},
        {"action": "fill", "ref": "e2", "text": "123456"},
        {"action": "click", "ref": "e3"},
        {"action": "assert", "kind": "url_contains", "value": "welcome"},
        {"action": "finish", "status": "success", "summary": "登录成功"},
    ]

    store = TraceStore(tmp_path)
    registry = TaskRegistry(store=store)
    task_id = await registry.start(
        goal="登录",
        human_takeover=False,
        llm=fake_llm,
        headless=True,
    )
    await registry.wait(task_id)

    result = registry.get_result(task_id)
    assert result is not None
    assert result.status == TaskStatus.SUCCESS
    assert result.steps == 6

    task_dir = store.task_dir(task_id)
    assert (task_dir / "trace.json").exists()
    assert (task_dir / "report.md").exists()
    assert (task_dir / "report.html").exists()
    assert (task_dir / "playwright" / "trace.zip").exists()
    assert any((task_dir / "screenshots").glob("*.png"))

    code = TestCodeGenerator(
        trace_dir=task_dir,
        test_name="test_login",
    ).generate()
    assert "def test_login(page: Page, context: BrowserContext) -> None:" in code
    assert (
        "page.get_by_role('textbox', name='用户名', exact=True)"
        ".fill('admin')" in code
    )
    assert (
        "page.get_by_role('textbox', name='密码', exact=True)"
        ".fill('123456')" in code
    )
    assert (
        "page.get_by_role('button', name='登录', exact=True)"
        ".click()" in code
    )
    assert "assert 'welcome' in page.url" in code

    generated_path = write_test_file(
        code,
        tmp_path / "test_generated_login.py",
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", str(generated_path), "-q"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
