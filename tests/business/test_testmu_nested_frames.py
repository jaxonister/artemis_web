"""TestMu AI Nested Frames 自然语言业务测试：同级 frame 与嵌套层级校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_testmu_nested_frames_structure_content_and_refresh() -> None:
    """校验 4 个同级 frame 与 frame-right 内嵌 frame-inner 的内容与层级。

    场景覆盖：打开 nested-frames → 确认 frame-top/left/right/bottom 四个
    同级 frame 内容 → 确认 frame-right 内嵌 frame-inner 内容与层级 →
    刷新后再次校验 4+1 frame 结构与内容恢复。
    """
    goal = """打开 https://www.testmuai.com/selenium-playground/nested-frames/ ，等待页面加载完成。
确认页面存在 4 个同级 iframe：frame-top 显示 "Top Frame" 与 id="frame-top"，frame-left 显示 "Left Frame" 与 id="frame-left"，frame-right 显示 "Right Frame" 与 id="frame-right" 且包含嵌套说明文案，frame-bottom 显示 "Bottom Frame" 与 id="frame-bottom"。
进一步确认只有 frame-right 内部嵌套了一个名为 frame-inner 的子 iframe，该子 iframe 显示 "Nested Inner Frame" 与 id="frame-inner"；frame-top、frame-left、frame-bottom 内部没有嵌套子 frame。校验 4 个同级 frame 与 frame-inner 的内容和父子层级正确。
然后刷新页面，等待加载完成后再次确认 4 个同级 frame 以及 frame-right 内嵌 frame-inner 的结构与内容保持不变。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
