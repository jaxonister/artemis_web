"""ParaBank 自然语言业务测试：注册、开户、转账与余额流水校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_parabank_register_open_account_and_transfer(
    unique_suffix: str,
) -> None:
    """新用户注册、开立储蓄账户、转账 10 美元并校验余额与流水。

    场景覆盖：注册 parabank_<suffix> 并自动登录 → Open New Account 开立
    SAVINGS 账户 → Transfer Funds 转账 10.00 → Transfer Complete 提示 →
    Accounts Overview 余额变化 → 账户流水包含该笔转账。
    """
    goal = f"""打开 https://parabank.parasoft.com/parabank/index.htm ，点击 Register 注册新用户，所有字段使用一次性测试数据：First Name 为 Auto，Last Name 为 Biz{unique_suffix}，Address 为 123 Test Street，City 为 Testville，State 为 CA，Zip Code 为 90001，Phone 为 555-0100，SSN 为 123-45-6789，Username 为 parabank_{unique_suffix}，Password 和 Confirm 均为 Biz@{unique_suffix}123。
点击 Register 提交注册并确认注册成功并已自动登录。进入 Accounts Overview 确认初始账户和余额；点击 Open New Account，账户类型选择 SAVINGS，从已有账户划转开立新账户，记录新账号。然后点击 Transfer Funds，Amount 填写 10，From 选择新开立的储蓄账户，To 选择原账户，点击 Transfer 提交转账。
验证页面显示 "Transfer Complete!"；回到 Accounts Overview 核对两个账户的余额已按转账 10 美元发生变化，再打开新账户的 Activity（交易流水），确认能看到这笔 10.00 的转账记录。不要进行 Bill Pay 或其它真实操作。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
