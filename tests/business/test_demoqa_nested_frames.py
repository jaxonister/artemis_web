"""DemoQA Nested Frames 自然语言业务测试：三层嵌套结构、文本与刷新校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_demoqa_nested_frames_structure_content_and_refresh() -> None:
    """校验 main → frame1 → 子 frame 三层嵌套结构、各层文本与刷新恢复。

    场景覆盖：打开 nestedframes → 确认三层嵌套结构与父/子 frame 文本 →
    校验 frame 内容与主页面隔离 → 刷新后再次确认结构不变。
    """
    goal = """打开 https://demoqa.com/nestedframes ，等待页面加载完成。
确认页面存在三层文档嵌套结构：主页面内有一个名为 frame1 的父 iframe（加载 sampleiframe.html），该父 iframe 内部还嵌套了一个子 iframe（srcdoc 内容）。读取并确认父 iframe 显示文本 "Parent frame"，子 iframe 显示文本 "Child Iframe"；同时确认主页面本身不直接包含 "Parent frame" 和 "Child Iframe" 文本，frame 内容相互隔离。
然后刷新页面，等待加载完成后再次确认主页面 → frame1 → 子 frame 的三层嵌套结构仍然存在，且父 iframe 文本仍为 "Parent frame"、子 iframe 文本仍为 "Child Iframe"。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
