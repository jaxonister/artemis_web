"""Mercury Tours 自然语言业务测试：注册登录并查询 New York 到 San Francisco 航班。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_mercury_tours_register_sign_on_and_flight_search(
    unique_suffix: str,
) -> None:
    """注册并登录后查询航班；外部站点无座位时如实标记 xfail。

    场景覆盖：注册 auto_biz_<suffix> → SIGN-ON 登录 → Flights 查询
    New York 到 San Francisco 往返航班。站点显示无座位时任务应按实际
    结果失败，用例不伪造订票通过并标记为外部原因 xfail。
    """
    email = f"auto_biz_{unique_suffix}@example.com"
    password = f"Biz@{unique_suffix}123"
    goal = f"""打开 https://demo.guru99.com/test/newtours/ ，点击 REGISTER 注册新用户：First Name 为 Auto，Last Name 为 Biz{unique_suffix}，Phone 为 5550100，Email 和 User Name 均为 {email}，Address 为 123 Test Street，City 为 Testville，State 为 CA，Postal Code 为 90001，Country 选择 UNITED STATES，Password 和 Confirm Password 均为 {password}。
提交注册并确认出现 "Thank you for registering."；然后点击 sign-in，在 SIGN-ON 页面使用用户名 {email} 和密码 {password} 登录，确认登录成功。
点击 Flights 进入航班查询页面，选择 round trip 往返，出发城市 fromPort 选择 New York，目的城市 toPort 选择 San Francisco，选择从 12 月 30 日出发、12 月 31 日返回，乘客人数 2，舱位 Business，航空公司选择 Unified Airlines，点击 Continue 查询航班。
如果结果页显示可用航班和票价，请如实总结查询到的航班结果；如果页面显示 "No Seats Avaialble" 或明确的无可用座位信息，请不要伪造订票或选座，直接以 failed 结束并在总结中明确写出页面显示的无座位信息。完成后总结实际结果。"""

    outcome = run_natural_task(goal)
    lowered_summary = outcome.summary.lower()
    is_no_seats = (
        "no seats" in lowered_summary
        or "no seat" in lowered_summary
        or "无座位" in outcome.summary
        or "没有座位" in outcome.summary
    )
    if outcome.status == "failed" and is_no_seats:
        assert outcome.report_html.exists(), describe_outcome(outcome)
        pytest.xfail(
            "Mercury Tours 外部站点无可用座位（No Seats Avaialble），"
            f"任务按实际状态失败：{outcome.summary.strip()}"
        )
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
