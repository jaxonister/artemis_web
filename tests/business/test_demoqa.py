"""DemoQA 自然语言业务测试：Practice Form 全字段填写与确认弹窗校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_demoqa_practice_form_full_submission(unique_suffix: str) -> None:
    """填写 Practice Form 全部字段并提交，校验确认弹窗中的字段值。

    场景覆盖：姓名/邮箱/性别/手机/出生日期/科目/爱好/地址/州与城市 →
    Submit → 确认弹窗标题与各字段值校验。
    """
    email = f"auto{unique_suffix}@example.com"
    goal = f"""打开 https://demoqa.com/automation-practice-form ，等待 Practice Form 加载完成。
填写表单全部字段：First Name 为 Auto，Last Name 为 Test，Email 为 {email}，Gender 选择 Female，Mobile 为 5551234567，Date of Birth 选择 1995 年 4 月 15 日（1995-04-15），Subjects 依次输入并选择 Maths 和 Computer Science，Hobbies 勾选 Reading，Current Address 填写 123 Test Street, Testville，State 选择 NCR，City 选择 Delhi。
点击 Submit 提交表单，等待确认弹窗出现。核对弹窗标题为 "Thanks for submitting the form"，并确认弹窗中 Student Name 为 Auto Test、Student Email 为 {email}、Gender 为 Female、Mobile 为 5551234567、Date of Birth 为 15 April,1995、Subjects 为 Maths, Computer Science、Hobbies 为 Reading、Address 为 123 Test Street, Testville、State and City 为 NCR Delhi。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
