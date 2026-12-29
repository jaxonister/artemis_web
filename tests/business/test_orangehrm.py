"""OrangeHRM 自然语言业务测试：管理员新增员工并在员工列表搜索校验。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_orangehrm_admin_add_employee_and_search(unique_suffix: str) -> None:
    """管理员登录后在 PIM 新增唯一员工，并在 Employee List 搜索验证。

    场景覆盖：Admin 登录 → PIM Add Employee 填写 Auto / Biz<suffix> →
    保存员工 → Employee List 按姓名搜索 → 确认员工记录出现在列表中。
    """
    goal = f"""打开 https://opensource-demo.orangehrmlive.com/web/index.php/auth/login ，使用用户名 Admin、密码 admin123 登录 OrangeHRM。
登录后进入 PIM 模块，点击 Add Employee，填写 First Name 为 Auto、Last Name 为 Biz{unique_suffix}，点击 Save 保存新员工，等待保存成功。
然后进入 Employee List 页面，在员工姓名搜索框中输入 Auto Biz{unique_suffix} 并点击 Search，确认搜索结果列表中能看到员工 Auto Biz{unique_suffix}，并核对姓名正确。
不要修改或删除其他员工数据。完成后以 success 结束并总结结果。该站点较慢，请耐心等待页面加载。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
