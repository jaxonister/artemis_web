"""Expand Testing Notes 自然语言业务测试：注册、新建 Work 笔记并编辑标题校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_expand_notes_register_create_and_edit_note(
    unique_suffix: str,
) -> None:
    """注册账号后新建 Work 分类笔记，编辑标题并在列表中校验结果。

    场景覆盖：注册 auto+<suffix>@example.com → 登录 → 新建 Work 笔记 →
    编辑标题 → 列表确认更新后的标题与描述。
    """
    goal = f"""打开 https://practice.expandtesting.com/notes/app ，进入注册页面注册新账号：Email 为 auto+{unique_suffix}@example.com，Name 为 Biz{unique_suffix}，Password 和 Confirm Password 均为 Biz@{unique_suffix}123，点击 Register 提交注册，注册成功后点击登录链接并用刚注册的邮箱和密码登录。
登录后点击 "+ Add Note"，分类选择 Work，标题填写 "Biz Note {unique_suffix}"，描述填写 "Business note description {unique_suffix}"，点击 Create 创建笔记。
在笔记列表中确认出现标题为 "Biz Note {unique_suffix}" 的笔记；点击该笔记的 Edit 按钮，将标题修改为 "Biz Note {unique_suffix} Updated"，点击 Save 保存。
确认笔记列表中的标题已更新为 "Biz Note {unique_suffix} Updated"，且笔记描述仍为 "Business note description {unique_suffix}"。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
