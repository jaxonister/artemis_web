"""Dolibarr 自然语言业务测试：客户、报价、订单、发票、收款与项目闭环。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business

# 制造业销售全流程 50+ 步长流程，任务预算高于默认 840 秒。
_LONG_TASK_BUDGET_SECONDS = 1800


def test_dolibarr_customer_quote_order_invoice_payment_workflow(
    unique_suffix: str,
) -> None:
    """从客户、联系人、产品到报价、订单、发票、收款与项目任务的全链路验证。

    场景覆盖：创建 Third party / Contact / Product → 报价单并 Validate →
    转 Sales order → 转 Customer invoice（付款条件为空时先 Set Payment Terms）→
    登记收款 → 创建 Project 与 Task → 复核各页面关联关系、金额与状态。
    """
    goal = f"""打开 https://demo.dolibarr.org/public/demo/index.php，选择 Company manufacturing products 演示配置，等待跳转到登录页面后使用 demo / demo 登录。
在 Third parties 创建客户：名称 Auto Manufacture {unique_suffix}，性质 Customer（若页面只有 Prospect 等可用客户类型则选择可用客户类型），地址 123 Test Street，城市 Testville，邮编 90001；国家：在国家下拉的搜索框中输入 United States 过滤后选中 United States（若确实不可用则保留默认并记录，不要反复尝试）；电话 555-0100，邮箱 auto+{unique_suffix}@example.com，保存并确认客户卡片创建成功。
在 Contacts 创建联系人并关联客户 Auto Manufacture {unique_suffix}：First Name Auto，Last Name Buyer{unique_suffix}，职位 Procurement Manager，邮箱 auto+{unique_suffix}@example.com，电话 0100000000（若出现电话格式校验提示，按提示修正后再提交），保存并确认关联客户。
在 Products 创建产品：名称 Auto Widget {unique_suffix}，类型 Product，销售价格 250，税率保持默认，保存并确认创建成功。
在 Commercial proposals 为客户 Auto Manufacture {unique_suffix} 创建报价单：标题/备注 Auto Proposal {unique_suffix}，添加明细行选择产品 Auto Widget {unique_suffix}、数量 2、单价 250、折扣 0；保存后确认不含税合计 500、含税总额按页面税率计算；点击 Validate 验证报价单，确认状态为已验证/已签署，不需要额外手动切换状态链接。
从该报价单通过页面转换操作创建 Sales order：确认关联客户 Auto Manufacture {unique_suffix} 和报价单 Auto Proposal {unique_suffix}，明细为 Auto Widget {unique_suffix} 数量 2，保存/验证订单并读取状态与总额。
从该订单创建 Customer invoice：确认关联客户与订单；检查 Payment Terms（付款条件），若为空点击 Set Payment Terms，选择页面可用的默认或立即付款条件（如 Immediate payment / Due on receipt 等实际可用项）并保存；点击 VALIDATE 验证发票并读取未付总额。
- 若 VALIDATE 后仍为 Draft 或页面出现 BLOCKEDLOG_HMAC_KEY 等错误/警告：读取并记录一次页面提示，立即停止重复验证，不再尝试登记收款，直接继续创建项目和任务，并在最终总结中如实说明未完成项，不要伪造成功。
- 若验证成功，再登记收款：金额等于未付总额，收款方式选择页面可用项（Cash 或 Bank transfer），日期字段使用页面日期选择器或快捷按钮并读取确认日期已写入，保存后确认发票状态变为已付款/已关闭且 Payment 列表可见该笔收款。
在 Projects 创建项目 Auto Project {unique_suffix}，关联客户 Auto Manufacture {unique_suffix}，添加任务 Installation Task {unique_suffix} 并设为页面可用的进行中状态，保存并确认项目和任务列表显示正确。
依次打开客户、产品、报价单、订单、发票、项目和任务页面，核对关联关系、金额和状态一致。
完成后以 success 结束并总结，未完成项如实列出。不要删除已有数据，不要修改系统设置。"""

    outcome = run_natural_task(
        goal,
        task_timeout_seconds=_LONG_TASK_BUDGET_SECONDS,
    )
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
