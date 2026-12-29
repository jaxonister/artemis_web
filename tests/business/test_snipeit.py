"""Snipe-IT 自然语言业务测试：IT 资产全生命周期。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business

# 资产全生命周期 50+ 步长流程，任务预算高于默认 840 秒。
_LONG_TASK_BUDGET_SECONDS = 1800


def test_snipeit_asset_lifecycle_workflow(unique_suffix: str) -> None:
    """创建基础数据、型号、用户、资产、配件与许可，完成领用、审计与归还。

    场景覆盖：Locations / Suppliers / Manufacturers / Categories → Asset Model →
    User → Asset → Checkout → Accessory Checkout → License Seat 分配 →
    Audit → Check in 并核对 History/Activity。
    """
    goal = f"""打开 https://demo.snipeitapp.com/login，使用 admin / password 登录。页面提示 DEMO MODE，部分设置功能可能被禁用，不要修改全局设置。
依次创建基础数据（均带唯一后缀）：Locations 创建 Auto Lab {unique_suffix}；Suppliers 创建 Auto Supplier {unique_suffix}；Manufacturers 创建 AutoBrand {unique_suffix}；Categories 创建 Auto Laptops {unique_suffix}（类别类型选 Asset/Laptop 或页面可用值）；Status Labels 使用已有的 Ready to Deploy，不要修改已有状态。
在 Asset Models 创建型号：Name AutoBook {unique_suffix}，Manufacturer AutoBrand {unique_suffix}，Category Auto Laptops {unique_suffix}，Model Number AB-{unique_suffix}，保存并确认型号详情。
在 Users 创建测试用户：First Name Auto，Last Name Employee{unique_suffix}，Username auto_{unique_suffix}，Email auto+{unique_suffix}@example.com，Password Biz@{unique_suffix}123，保存并确认用户创建成功。
在 Assets 创建资产：Asset Tag AUTO-{unique_suffix}，Serial SN-{unique_suffix}，Model AutoBook {unique_suffix}，Status Ready to Deploy，Location Auto Lab {unique_suffix}，Purchase Date 2026-12-01，Purchase Cost 1200，Warranty 24 months，Supplier Auto Supplier {unique_suffix}；保存并确认资产详情信息完整。
将资产 Checkout 给用户 Auto Employee{unique_suffix}，确认资产状态变为 Deployed 且显示当前使用人；打开用户详情页确认资产在用户名下。
在 Accessories 创建配件：Name Auto Dock {unique_suffix}，Quantity 3（或页面可填的可用数量），保存后 Checkout 1 个配件给 Auto Employee{unique_suffix}，确认配件剩余数量减少且用户页面显示领用记录。
在 Licenses 创建软件许可：Name Auto Software {unique_suffix}，Seats 2，保存后分配 1 个 Seat 给 Auto Employee{unique_suffix}，确认剩余 Seat 数为 1。
对资产 AUTO-{unique_suffix} 执行 Audit：位置选择 Auto Lab {unique_suffix}，Next Audit Date 填写 2027-06-01，保存并确认资产历史出现审计记录。
将资产从 Auto Employee{unique_suffix} Check in 归还，确认状态恢复为 Ready to Deploy、当前位置为 Auto Lab {unique_suffix}；打开资产 History/Activity 确认包含创建、Checkout、Audit、Checkin 记录。
完成后以 success 结束并总结资产、用户、配件、许可和归还状态。不要删除已有记录，不要修改系统级设置；如果 DEMO MODE 禁用某个创建功能，请如实记录实际结果，不要伪造成功。"""

    outcome = run_natural_task(
        goal,
        task_timeout_seconds=_LONG_TASK_BUDGET_SECONDS,
    )
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
