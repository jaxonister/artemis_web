"""SuiteCRM 自然语言业务测试：客户、线索、商机、报价与活动闭环。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business

# 多模块 50+ 步长流程，任务预算高于默认 840 秒。
_LONG_TASK_BUDGET_SECONDS = 1800


def test_suitecrm_lead_to_closed_won_sales_workflow(
    unique_suffix: str,
) -> None:
    """从客户、联系人、线索到商机、报价、活动，最终推进商机为 Closed Won。

    场景覆盖：创建 Account / Contact / Lead / Opportunity / Quote →
    创建 Task / Call / Meeting 并关联 → 商机阶段流转至 Closed Won →
    检查客户关联记录与各模块按后缀搜索。
    """
    goal = f"""打开 https://demo.suiteondemand.com/index.php?action=Login&module=Users，使用 will / will 登录 SuiteCRM Demo。
在 Accounts 创建客户：名称 AutoCRM Holdings {unique_suffix}，电话 555-0100，网站 https://auto-{unique_suffix}.example.com，行业 Technology，账单地址 Street 123 Test Street、City Testville、State CA、Postal Code 90001、Country USA；保存并确认客户详情创建成功。
在 Contacts 创建联系人并关联客户 AutoCRM Holdings {unique_suffix}：First Name Auto，Last Name Buyer{unique_suffix}，Title Procurement Manager，Email auto+{unique_suffix}@example.com，Phone 555-0100，保存并确认关联客户。
在 Leads 创建线索：First Name Auto，Last Name Lead{unique_suffix}，Company AutoLead Co {unique_suffix}，Email auto+{unique_suffix}@example.com，Status New，Source Web Site，保存并确认 Leads 列表中可查到。
在 Opportunities 创建商机：名称 Auto Opportunity {unique_suffix}，关联 Account AutoCRM Holdings {unique_suffix}，Amount 25000，Expected Close Date 2027-01-31，Sales Stage Qualification，保存并确认金额和阶段正确。
在 Quotes 创建报价单：名称 Auto Quote {unique_suffix}，关联 Account AutoCRM Holdings {unique_suffix}，关联 Opportunity Auto Opportunity {unique_suffix}，添加一条产品/服务明细（若 LINE ITEMS 区域未展开，先点击 LINE ITEMS 标题展开，再点击 ADD GROUP/ADD ROW 添加一行）：名称 Implementation Service、数量 1、单价 25000、行总价 25000（如界面要求选择已有产品/服务则选择页面可用的现有服务），保存并确认报价总额 25000。
创建活动并关联商机 Auto Opportunity {unique_suffix}：Task 标题 Follow up {unique_suffix}、状态 Not Started、优先级 High、截止日期 2027-01-15；Call 标题 Discovery Call {unique_suffix}、状态 Planned、时长 30 分钟；Meeting 标题 Proposal Review {unique_suffix}、状态 Planned、时长 60 分钟、关联联系人 Auto Buyer{unique_suffix}。
返回 Auto Opportunity {unique_suffix} 编辑：先将 Sales Stage 改为 Needs Analysis 并保存，再改为 Proposal/Price Quote 并保存，最后改为 Closed Won，Amount 保持 25000，保存并确认阶段显示 Closed Won。
返回 Account AutoCRM Holdings {unique_suffix} 详情页检查关联的 Contact、Opportunity、Quote 和活动记录，再到各模块列表通过随机后缀搜索并确认所有测试记录可查询。
完成后以 success 结束并总结各模块创建和关联结果。不要删除已有记录，不要修改系统设置。"""

    outcome = run_natural_task(
        goal,
        task_timeout_seconds=_LONG_TASK_BUDGET_SECONDS,
    )
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
