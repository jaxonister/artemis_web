"""TestMu AI Playground 自然语言业务测试：表单回显与滑块调整。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_testmu_playground_simple_form_and_slider() -> None:
    """校验 Simple Form 输入回显与 Drag & Drop Sliders 滑块调整到 95。

    场景覆盖：Simple Form Demo 输入 Hello Artemis → Get Checked Value 回显
    校验 → Drag & Drop Sliders 第一个滑块调到 95 并校验输出。
    """
    goal = """打开 https://www.testmuai.com/selenium-playground/simple-form-demo/ ，等待页面控件可用。在 Simple Form Demo 的输入框中输入 "Hello Artemis"，点击 Get Checked Value 按钮，确认页面回显 "Hello Artemis"。
然后打开 https://www.testmuai.com/selenium-playground/drag-drop-range-sliders-demo/ ，将第一个滑块（slider1）的值调整到 95，确认滑块值为 95 且输出显示为 95。
该站点为 Next.js 应用，页面加载后请稍等片刻再操作控件。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
