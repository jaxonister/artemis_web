"""Conduit 自然语言业务测试：注册、发布文章并在详情与 My Posts 验证。"""

from __future__ import annotations

import pytest

from helpers import describe_outcome, run_natural_task

pytestmark = pytest.mark.business


def test_conduit_register_publish_article_and_verify_posts(
    unique_suffix: str,
) -> None:
    """注册账号后发布带标签文章，在详情页与 My Posts 列表校验。

    场景覆盖：注册 auto_biz_<suffix> 并登录 → New Article 填写标题、正文、
    标签 automaton → 发布 → 详情页校验标题/正文/标签 → My Posts 列表校验。
    """
    goal = f"""打开 https://conduit.bondaracademy.com/ ，点击 Sign up 注册新用户：Username 为 auto_biz_{unique_suffix}，Email 为 auto+{unique_suffix}@example.com，Password 为 Biz@{unique_suffix}123，注册成功后确认已登录。
点击 New Article 发布文章：Article Title 填写 "Biz Article {unique_suffix}"，正文填写 "This is a business test article body for Artemis."，Tags 输入 automaton 并确认标签已添加，点击 Publish Article 发布。
发布后确认进入文章详情页，核对标题包含 "Biz Article {unique_suffix}"、正文正确显示、标签 automaton 可见。然后点击导航中的 My Posts 进入个人文章列表，确认列表中出现标题为 "Biz Article {unique_suffix}" 的文章。
完成后以 success 结束并总结结果。"""

    outcome = run_natural_task(goal)
    assert outcome.exit_code == 0, describe_outcome(outcome)
    assert outcome.status == "success", describe_outcome(outcome)
    assert outcome.report_html.exists(), describe_outcome(outcome)
