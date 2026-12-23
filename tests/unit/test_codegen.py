"""测试代码生成单元测试。"""

import ast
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


def test_locator_uses_frame_prefix() -> None:
    """iframe 内元素应带 page.frames[n] 前缀。"""
    code = locator_to_code(
        {
            "frame_index": 1,
            "role": "button",
            "name": "提交",
            "test_id": "",
        }
    )
    assert code == "page.frames[1].get_by_role('button', name='提交')"


def test_locator_prefers_xpath_when_disambiguated() -> None:
    """运行时靠 XPath 消歧的元素，生成代码应使用精确 XPath。"""
    code = locator_to_code(
        {
            "role": "button",
            "name": "一级建造师",
            "xpath": "/html/body/div[2]/button[3]",
        },
        strategy="css_disambiguated",
    )
    assert code == "page.locator('xpath=/html/body/div[2]/button[3]')"


def test_locator_replays_text_strategy() -> None:
    """运行时命中 text 策略时，生成代码应直接使用文本定位。"""
    code = locator_to_code(
        {
            "role": "button",
            "name": "一级建造师",
            "text": "一级建造师",
        },
        strategy="text",
    )
    assert code == "page.get_by_text('一级建造师')"


def test_locator_replays_css_strategy() -> None:
    """运行时命中 css 策略时，生成代码应直接使用 CSS 路径。"""
    code = locator_to_code(
        {
            "role": "button",
            "name": "登录",
            "css_path": "#login-btn",
        },
        strategy="css",
    )
    assert code == "page.locator('#login-btn')"


def test_generator_check_uses_click_for_custom_control(tmp_path: Path) -> None:
    """自绘控件的 check 应生成 click 而不是 set_checked。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "check", "ref": "e1", "checked": True},
                "target": {
                    "role": "checkbox",
                    "name": "复选框",
                    "tag": "span",
                    "xpath": "/html/body/div/span[1]",
                },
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
    assert "_is_checked(" in code
    assert ".click()" in code
    assert "set_checked" not in code


def test_generator_check_uses_set_checked_for_native(tmp_path: Path) -> None:
    """原生复选框的 check 仍生成 set_checked。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "check", "ref": "e1", "checked": True},
                "target": {
                    "role": "checkbox",
                    "name": "记住我",
                    "tag": "input",
                    "type": "checkbox",
                    "xpath": "/html/body/input[1]",
                },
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
    assert ".set_checked(True)" in code


def test_generator_page_level_assertions(tmp_path: Path) -> None:
    """页面级断言与 read(alerts) 应生成可执行代码。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "read", "kind": "alerts"},
                "target": {},
                "result": {"status": "ok"},
            },
            {
                "index": 2,
                "action": {
                    "action": "assert",
                    "kind": "alert_contains",
                    "value": "登录成功",
                },
                "target": {},
                "result": {"status": "ok"},
            },
            {
                "index": 3,
                "action": {
                    "action": "assert",
                    "kind": "no_error_alert",
                },
                "target": {},
                "result": {"status": "ok"},
            },
            {
                "index": 4,
                "action": {
                    "action": "assert",
                    "kind": "page_text_not_contains",
                    "value": "用户名或密码错误",
                },
                "target": {},
                "result": {"status": "ok"},
            },
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_x",
    ).generate()
    assert "alerts = _alerts(page)" in code
    assert "alert['text']" in code
    assert "alert['level'] == 'error'" in code
    assert "not_to_contain_text" in code
    assert "_ALERT_JS" in code
    assert "_is_checked" in code
    ast.parse(code)


def test_generator_expands_batch(tmp_path: Path) -> None:
    """批量动作应展开为独立的 pytest 语句。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "批量登录", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {
                    "action": "batch",
                    "steps": [
                        {
                            "action": "fill",
                            "ref": "e1",
                            "text": "admin",
                        },
                        {"action": "click", "ref": "e2"},
                    ],
                },
                "targets": [
                    {"role": "textbox", "name": "用户名"},
                    {"role": "button", "name": "登录"},
                ],
                "target": {},
                "strategy": "",
                "result": {"status": "ok"},
            }
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_batch",
    ).generate()
    assert "get_by_role('textbox', name='用户名')" in code
    assert ".fill('admin')" in code
    assert "get_by_role('button', name='登录')" in code
    assert ".click()" in code
    ast.parse(code)


def test_generator_read_table_and_iframe_text(tmp_path: Path) -> None:
    """read(table) 与 read(text, frame_index) 应生成可执行代码。"""
    trace_dir = tmp_path / "task"
    _write_trace(
        trace_dir,
        status={"task_id": "t", "goal": "g", "status": "success"},
        steps=[
            {
                "index": 1,
                "action": {"action": "read", "kind": "table"},
                "target": {},
                "result": {"status": "ok"},
            },
            {
                "index": 2,
                "action": {
                    "action": "read",
                    "kind": "text",
                    "frame_index": 1,
                },
                "target": {},
                "result": {"status": "ok"},
            },
        ],
    )
    code = TestCodeGenerator(
        trace_dir=trace_dir,
        test_name="test_read",
    ).generate()
    assert "table_text" in code
    assert "page.frames[1].locator('body').inner_text()" in code
    ast.parse(code)
