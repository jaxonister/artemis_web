"""Automation Exercise 自然语言业务测试：注册、搜索 Blue Top 并数量 2 加购校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_automation_exercise_register_search_and_add_to_cart(
    unique_suffix: str,
) -> None:
    """注册新用户后搜索 Blue Top，以数量 2 加购并在购物车校验。

    场景覆盖：注册 AutoBiz<suffix> → Products 搜索 Blue Top → 详情页设置
    数量 2 加入购物车 → Cart 校验商品名称、数量与价格。
    """
    goal = f"""打开 https://automationexercise.com/ ，注册一个新测试用户：姓名 AutoBiz{unique_suffix}，邮箱 auto+{unique_suffix}@example.com，密码 Biz@{unique_suffix}123，个人资料使用测试数据（地址 123 Test Street, Testville, California, 90001，手机 5550100），完成注册并确认已登录。
进入 Products 页面搜索 "Blue Top"，打开 Blue Top 商品详情页，将数量设为 2 并点击 Add to cart 加入购物车，然后进入购物车页面。
在 Cart 页面确认商品名称为 Blue Top、数量为 2、单价 Rs. 500、小计和总价均为 Rs. 1000。不要提交支付。该站点可能较慢，请耐心等待页面加载。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
