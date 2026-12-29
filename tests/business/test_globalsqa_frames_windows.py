"""GlobalSQA Frames And Windows 自然语言业务测试：iframe 懒加载、新页打开与遮罩处理。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_globalsqa_frames_and_windows_navigation() -> None:
    """校验 iFrame 标签懒加载与培训链接点击，以及新标签/新窗口打开关闭。

    场景覆盖：安全处理 Google vignette 广告遮罩（不点击广告）→ iFrame 标签
    等待懒加载 iframe 并校验 Trainings 内容 → 点击培训链接 → New Tab 与
    New Window 标签点击 Click Here 验证新页面打开/关闭（按实际页面能力）。
    """
    goal = """打开 https://www.globalsqa.com/demo-site/frames-and-windows/ ，等待页面加载完成。如果页面出现 Google vignette 广告遮罩（例如 id 为 google_vignette 的全屏遮罩），请按 Escape 或安全忽略/关闭遮罩并恢复页面可滚动，绝不点击任何广告内容。
点击 iFrame 标签页，等待懒加载的 iframe（name 为 globalSqa，内容来自 /trainings/）加载完成。确认 iframe 内显示 "Trainings" 标题以及培训课程列表（例如 "Selenium 3.0 Training" 和 "Appium Training"），并尝试点击 "Selenium 3.0 Training" 链接，确认 iframe 内跳转到培训详情页，而顶层页面地址保持不变。如果点击前再次出现广告遮罩，按同样方式安全处理。
刷新页面（或重新打开页面）后重新切换到 iFrame 标签，确认 iframe 中的培训列表可以再次加载。
然后切换到 "Open New Tab" 标签，点击页面中的 "Click Here"，确认打开了新的标签页，等待新页面加载后关闭新标签页并回到原页面；再切换到 "Open New Window" 标签，点击 "Click Here"，确认打开新窗口或新页面后关闭并回到原页面。若站点当前能力无法打开新窗口，请如实记录实际结果，不要伪造成功。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
