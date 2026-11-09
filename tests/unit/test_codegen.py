"""测试代码生成单元测试。"""

import json
from pathlib import Path

from artemis_web.codegen.generator import TestCodeGenerator, write_test_file
from artemis_web.codegen.locators import locator_to_code


def test_locator_prefers_role() -> None:
    """有 role+name 时应优先使用语义定位。"""
    code = locator_to_code(
        {
            "role": "button",
            "name": "登录",
            "test_id": "",
            "css_path": "button:nth-of-type(1)",
        }
    )
    assert code == "page.get_by_role('button', name='登录')"


def test_locator_prefers_test_id() -> None:
    """有 test_id 时应最优先。"""
    code = locator_to_code({"test_id": "login-btn", "role": "button", "name": "登录"})
    assert code == "page.get_by_test_id('login-btn')"


def test_generator_emits_pytest_file(tmp_path: Path) -> None:
    """应生成可读的 pytest 测试代码。"""
    trace_dir = tmp_path / "task"
    (trace_dir / "steps").mkdir(parents=True)
    (trace_dir / "status.json").write_text(
        json.dumps(
            {"task_id": "t1", "goal": "登录", "status": "success"}
        ),
        encoding="utf-8",
    )
    (trace_dir / "trace.json").write_text(
        json.dumps(
            [
                {
                    "index": 1,
                    "action": {"action": "navigate", "url": "https://x.test"},
                    "result": {"status": "ok"},
                    "target": {},
                    "before_url": "",
                    "after_url": "https://x.test",
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    code = TestCodeGenerator(trace_dir=trace_dir, test_name="test_login").generate()
    assert "def test_login(page: Page, context: BrowserContext) -> None:" in code
    assert "page.goto('https://x.test')" in code


def _write_trace(
    trace_dir: Path,
    *,
    status: dict,
    steps: list[dict],
) -> None:
    trace_dir.mkdir(parents=True, exist_ok=True)
    (trace_dir / "status.json").write_text(
        json.dumps(status, ensure_ascii=False),
        encoding="utf-8",
    )
    (trace_dir / "trace.json").write_text(
        json.dumps(steps, ensure_ascii=False),
        encoding="utf-8",
    )


def test_generator_skips_failed_steps(tmp_path: Path) -> None:
    """失败步骤不应进入生成的测试代码。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "click", "ref": "e1"},
                "target": {"role": "button", "name": "坏的"},
                "result": {"status": "error"},
                "before_url": "",
                "after_url": "",
            },
            {
                "index": 2,
                "action": {"action": "click", "ref": "e2"},
                "target": {"role": "button", "name": "好的"},
                "result": {"status": "ok"},
                "before_url": "",
                "after_url": "",
            },
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_x",
    ).generate()
    assert "坏的" not in code
    assert "page.get_by_role('button', name='好的').click()" in code


def test_generator_count_without_target_is_comment(tmp_path: Path) -> None:
    """缺少目标元素的 count 断言应降级为注释而不是抛异常。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "assert", "kind": "count", "expected": 3},
                "target": {},
                "result": {"status": "ok"},
                "before_url": "",
                "after_url": "",
            }
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_x",
    ).generate()
    assert "# 断言：元素总数应为 3" in code


def test_generator_coordinate_fallback_comment(tmp_path: Path) -> None:
    """坐标兜底步骤应生成 mouse.click 并带中文提示。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "click", "ref": "e1"},
                "target": {
                    "bbox": {"x": 10, "y": 20, "width": 100, "height": 40}
                },
                "strategy": "coordinate",
                "result": {"status": "ok"},
                "before_url": "",
                "after_url": "",
            }
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_x",
    ).generate()
    assert "page.mouse.click(60, 40)" in code
    assert "坐标兜底" in code


def test_write_test_file_refuses_overwrite(tmp_path: Path) -> None:
    """默认不允许覆盖已有测试文件。"""
    output = tmp_path / "test_x.py"
    output.write_text("old", encoding="utf-8")
    try:
        write_test_file("new", output)
    except FileExistsError:
        pass
    else:
        raise AssertionError("应拒绝覆盖已存在文件")
