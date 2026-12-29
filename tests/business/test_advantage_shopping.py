"""Advantage Online Shopping 自然语言业务测试：选购笔记本电脑并校验购物车。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_advantage_shopping_laptop_cart_verification() -> None:
    """打开首页等待 SPA 加载，进入 LAPTOPS 选购 HP Chromebook 并校验购物车。

    场景覆盖：首页等待 SPA → LAPTOPS 分类 → HP Chromebook 详情 →
    数量 2 加购 → 购物车名称、数量与价格校验 → 不进入支付。
    """
    goal = """打开 https://www.advantageonlineshopping.com/ ，等待 SPA 首页加载完成。
进入 LAPTOPS 分类，找到并打开 "HP Chromebook 14 G1(ENERGY STAR)" 商品详情页，确认商品名称为 HP Chromebook。
将商品数量设为 2，点击 ADD TO CART 加入购物车。点击购物车图标打开购物车页面，确认购物车中商品名称包含 HP Chromebook、数量为 2、价格为 $599.98，小计与总计均为 $599.98。
不要进行支付或提交订单。该站点是较慢的 SPA，请耐心等待页面内容和元素出现。完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
