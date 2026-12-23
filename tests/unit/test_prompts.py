"""提示词格式化单元测试。"""

from artemis_web.drivers.types import AlertDescriptor, ElementDescriptor
from artemis_web.llm.prompts import (
    SYSTEM_PROMPT,
    build_user_prompt,
    format_alerts,
    format_elements,
)


def test_format_elements_shows_tag_and_class_for_unnamed() -> None:
    """无名元素应输出标签与类名，避免模型瞎猜。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                tag="i",
                class_name="icon-eye",
            )
        ]
    )
    assert "tag=i" in text
    assert "class=icon-eye" in text


def test_format_elements_keeps_named_element_compact() -> None:
    """有名称的元素不额外输出标签与类名。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="button",
                name="立即登录",
                tag="div",
                class_name="btn-primary",
            )
        ]
    )
    assert 'button  "立即登录"' in text
    assert "tag=" not in text
    assert "class=" not in text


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


def test_system_prompt_contains_url_guess_guidance() -> None:
    """系统提示词应禁止凭猜测拼接 URL。"""
    assert "不要凭猜测拼接 URL" in SYSTEM_PROMPT
    assert "优先点击页面上的入口链接" in SYSTEM_PROMPT


def test_system_prompt_contains_batch_and_dismiss_guidance() -> None:
    """系统提示词应包含批量和弹窗清理指引。"""
    assert "batch" in SYSTEM_PROMPT
    assert "dismiss_overlays" in SYSTEM_PROMPT
    assert "登录成功后不要 reload" in SYSTEM_PROMPT


def test_system_prompt_contains_search_and_autocomplete_guidance() -> None:
    """系统提示词应包含搜索提交与联想选择指引。"""
    assert "press_key Enter" in SYSTEM_PROMPT
    assert "从联想列表选择具体项" in SYSTEM_PROMPT
    assert "先切换城市" in SYSTEM_PROMPT
    assert "不要直接 navigate 拼接查询 URL" in SYSTEM_PROMPT


def test_system_prompt_contains_ocr_and_eval_js_guidance() -> None:
    """系统提示词应包含字体混淆 OCR 与 eval_js 约束。"""
    assert "字体混淆" in SYSTEM_PROMPT
    assert "不要调用 eval_js" in SYSTEM_PROMPT


def test_system_prompt_contains_finish_and_frame_guidance() -> None:
    """系统提示词应约束 finish 证据、iframe/表格读取与标签页关闭。"""
    assert "finish(success) 前必须逐项核对任务目标" in SYSTEM_PROMPT
    assert 'read(kind="text", frame_index=N)' in SYSTEM_PROMPT
    assert 'read(kind="table")' in SYSTEM_PROMPT
    assert 'tabs(operation="close"' in SYSTEM_PROMPT
    assert "dialog_text" in SYSTEM_PROMPT


def test_format_elements_shows_current_value() -> None:
    """输入框当前值应输出给模型，避免误判为空。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="textbox",
                name="请输入功能模块",
                tag="input",
                type="text",
                placeholder="请输入功能模块",
                value="需求管理",
            )
        ]
    )
    assert 'value="需求管理"' in text


def test_format_elements_masks_password_value() -> None:
    """密码输入框的值不得在元素列表中暴露。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="textbox",
                name="密码",
                tag="input",
                type="password",
                placeholder="密码",
                value="hogwarts",
            )
        ]
    )
    assert 'value="***"' in text
    assert "hogwarts" not in text


def test_format_elements_truncates_long_value() -> None:
    """过长输入值应截断。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="textbox",
                name="需求描述",
                tag="input",
                type="text",
                value="很长" * 100,
            )
        ]
    )
    assert "…" in text


def test_build_user_prompt_injects_task_memory() -> None:
    """任务记忆应注入提示词的 task_memory 区块。"""
    prompt = build_user_prompt(
        goal="填表",
        url="https://x.test",
        title="表单",
        elements=[],
        transcript_text="",
        last_result="",
        task_memory_text="当前页面已填字段：\n- 需求名称 = 嵌入式",
    )
    assert "<task_memory>" in prompt
    assert "需求名称 = 嵌入式" in prompt
    assert "</task_memory>" in prompt


def test_system_prompt_contains_memory_guidance() -> None:
    """系统提示词应说明任务记忆、重复填写跳过与可选 memory 字段。"""
    assert "<task_memory>" in SYSTEM_PROMPT
    assert "同字段同值重复写入会被自动跳过" in SYSTEM_PROMPT
    assert "可选 `memory` 字段" in SYSTEM_PROMPT
    assert 'value="..."' in SYSTEM_PROMPT
