"""SauceDemo 自然语言业务测试：标准用户登录、排序加购与下单确认。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_saucedemo_standard_user_checkout(unique_suffix: str) -> None:
    """标准用户登录后按价格降序加购两件商品并完成结算下单。

    场景覆盖：登录 → 价格降序排序 → 加购两件商品 → 购物车数量校验 →
    Checkout 填写收货信息 → Finish 提交订单 → 确认页成功文案。
    """
    goal = f"""打开 https://www.saucedemo.com/ ，使用用户名 standard_user、密码 secret_sauce 登录。
进入商品列表后，把排序方式选择为价格从高到低（Price (high to low)），确认商品按价格从高到低降序排列。
把排序后前两件商品分别点击 Add to cart 加入购物车，打开购物车页面确认两件商品都在且每件数量为 1。
点击 Checkout，填写 First Name 为 Auto、Last Name 为 Biz{unique_suffix}、Zip/Postal Code 为 90001，点击 Continue 进入订单摘要页，确认两件商品和合计金额正确，再点击 Finish 提交订单。
验证页面出现 "Thank you for your order!"。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
