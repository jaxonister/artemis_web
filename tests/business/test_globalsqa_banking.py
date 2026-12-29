"""GlobalSQA Banking 自然语言业务测试：经理建户、客户存款与交易记录校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_globalsqa_banking_manager_open_account_and_deposit(
    unique_suffix: str,
) -> None:
    """经理新增客户并开户，客户登录存款 100 后在交易记录中校验。

    场景覆盖：Bank Manager Login → Add Customer（Auto / Biz<suffix>）→
    Open Account（Dollar）→ Customer Login → Deposit 100 → Transactions 校验。
    """
    goal = f"""打开 https://www.globalsqa.com/angularJs-protractor/BankingProject/ ，点击 Bank Manager Login 进入经理页面。
点击 Add Customer 页签，填写 First Name 为 Auto、Last Name 为 Biz{unique_suffix}、Post Code 为 90001，点击 Add Customer 提交，确认弹窗提示客户添加成功。
点击 Open Account 页签，选择客户 Auto Biz{unique_suffix}、币种 Dollar，点击 Process 开户，记录弹窗返回的新账号。
点击 Home 返回首页，再点击 Customer Login，选择客户 Auto Biz{unique_suffix} 并点击 Login 登录，确认欢迎信息显示 Auto Biz{unique_suffix} 且余额为 0。
点击 Deposit 页签，在 Amount 输入 100 并提交，确认存款成功且余额变为 100。最后点击 Transactions 页签，确认交易列表中能看到这笔 100 的 Credit 存款记录，账号与前面开户账号一致。
不要点击 Reset 按钮。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
