"""提示词格式化单元测试。"""

from artemis_web.drivers.types import AlertDescriptor
from artemis_web.llm.prompts import (
    SYSTEM_PROMPT,
    build_user_prompt,
    format_alerts,
)


def test_format_alerts_single() -> None:
    """单条提示应以页面提示开头并带图标。"""
    text = format_alerts(
        [AlertDescriptor(text="用户名或密码错误", level="error")]
    )
    assert text.startswith("页面提示：")
    assert "⚠" in text
    assert "用户名或密码错误" in text


def test_format_alerts_multiple() -> None:
    """多条提示应逐行展示。"""
    text = format_alerts(
        [
            AlertDescriptor(text="错误一", level="error"),
            AlertDescriptor(text="信息二", level="info"),
        ]
    )
    assert "⚠ 错误一" in text
    assert "ℹ 信息二" in text


def test_build_user_prompt_puts_alerts_first() -> None:
    """提示块应位于用户提示词最顶部。"""
    prompt = build_user_prompt(
        goal="检查登录",
        url="https://x.test",
        title="登录",
        elements=[],
        transcript_text="",
        last_result="",
        alerts=[
            AlertDescriptor(text="用户名或密码错误", level="error")
        ],
    )
    assert prompt.startswith("页面提示：")


def test_system_prompt_contains_feedback_guidance() -> None:
    """系统提示词应包含反馈判断指引。"""
    assert "页面提示" in SYSTEM_PROMPT
    assert "finish(failed)" in SYSTEM_PROMPT
    assert "不要连续重复点击" in SYSTEM_PROMPT
