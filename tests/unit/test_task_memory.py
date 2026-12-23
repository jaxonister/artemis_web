"""任务字段与进度记忆单元测试。"""

from artemis_web.drivers.types import ElementDescriptor, PageSnapshot
from artemis_web.llm.schemas import (
    CheckAction,
    FillAction,
    ReadAction,
    TypeAction,
)
from artemis_web.memory.task_memory import TaskMemory

PAGE = "http://0.0.0.0:5001/v2/requirement/issues/create"
OTHER_PAGE = "http://0.0.0.0:5001/v2/projects"


def _input(
    *,
    ref: str = "e1",
    placeholder: str = "请输入需求名称",
    name: str = "",
    label: str = "",
    value: str = "",
    type: str = "text",
    checked: bool = False,
) -> ElementDescriptor:
    return ElementDescriptor(
        ref=ref,
        role="textbox",
        name=name or placeholder,
        tag="input",
        type=type,
        label=label,
        placeholder=placeholder,
        value=value,
        checked=checked,
        xpath="/html/body/form/input[1]",
    )


def _snapshot(*elements: ElementDescriptor, url: str = PAGE) -> PageSnapshot:
    return PageSnapshot(url=url, title="需求", elements=list(elements))


def test_pending_fill_is_verified_by_next_snapshot() -> None:
    """填写后下一步快照值一致时应标记为已验证。"""
    memory = TaskMemory()
    element = _input()
    memory.record_write(
        element=element,
        operation="fill",
        value="嵌入式系统基础功能需求",
        step_index=1,
        page_key=PAGE,
    )
    assert memory.format_for_prompt(page_key=PAGE).count("待确认字段") == 1
    memory.reconcile(
        snapshot=_snapshot(
            _input(value="嵌入式系统基础功能需求"),
        ),
        step_index=2,
    )
    field = next(iter(memory.fields.values()))
    assert field.status == "verified"
    assert field.value == "嵌入式系统基础功能需求"
    assert field.verified_step == 2
    text = memory.format_for_prompt(page_key=PAGE)
    assert "当前页面已填字段（已验证）" in text
    assert "嵌入式系统基础功能需求" in text
    assert "第 2 步确认" in text


def test_pending_fill_with_empty_value_records_attempt() -> None:
    """填写后值为空应记录未生效尝试而不是当成已填。"""
    memory = TaskMemory()
    element = _input(placeholder="提出日期")
    memory.record_write(
        element=element,
        operation="fill",
        value="2025-06-01",
        step_index=48,
        page_key=PAGE,
    )
    memory.reconcile(
        snapshot=_snapshot(_input(placeholder="提出日期", value="")),
        step_index=49,
    )
    field = next(iter(memory.fields.values()))
    assert field.status == "not_persisted"
    assert len(memory.attempts) == 1
    attempt = memory.attempts[0]
    assert attempt.step == 48
    assert attempt.attempted_value == "2025-06-01"
    assert attempt.actual_value == ""
    text = memory.format_for_prompt(page_key=PAGE)
    assert "未生效尝试" in text
    assert "2025-06-01" in text
    assert "填写后字段值为空" in text


def test_duplicate_same_value_is_skipped() -> None:
    """已验证字段同值重复 fill/type 应返回跳过说明。"""
    memory = TaskMemory()
    element = _input()
    memory.record_write(
        element=element,
        operation="fill",
        value="嵌入式",
        step_index=1,
        page_key=PAGE,
    )
    memory.reconcile(
        snapshot=_snapshot(_input(value="嵌入式")),
        step_index=2,
    )
    message = memory.duplicate_message(
        action=FillAction(ref="e1", text="嵌入式"),
        element=element,
        page_key=PAGE,
    )
    assert "已跳过重复填写" in message
    assert "第 2 步已确认" in message
    type_message = memory.duplicate_message(
        action=TypeAction(ref="e1", text="嵌入式"),
        element=element,
        page_key=PAGE,
    )
    assert "已跳过重复填写" in type_message
    different = memory.duplicate_message(
        action=FillAction(ref="e1", text="新需求名称"),
        element=element,
        page_key=PAGE,
    )
    assert different == ""
    submit = memory.duplicate_message(
        action=FillAction(ref="e1", text="嵌入式", submit=True),
        element=element,
        page_key=PAGE,
    )
    assert submit == ""


def test_duplicate_check_state_is_skipped() -> None:
    """复选框状态一致时应跳过重复勾选。"""
    memory = TaskMemory()
    element = _input(
        placeholder="同意协议",
        type="checkbox",
    )
    memory.record_write(
        element=element,
        operation="check",
        value="checked",
        step_index=1,
        page_key=PAGE,
        kind="checked",
    )
    memory.reconcile(
        snapshot=_snapshot(
            _input(placeholder="同意协议", type="checkbox", checked=True)
        ),
        step_index=2,
    )
    message = memory.duplicate_message(
        action=CheckAction(ref="e1", checked=True),
        element=element,
        page_key=PAGE,
    )
    assert "已跳过重复填写" in message
    other = memory.duplicate_message(
        action=CheckAction(ref="e1", checked=False),
        element=element,
        page_key=PAGE,
    )
    assert other == ""


def test_read_value_marks_field_verified() -> None:
    """read(kind=value) 应把字段记录为已验证。"""
    memory = TaskMemory()
    element = _input(placeholder="提出日期")
    memory.record_action_result(
        action=ReadAction(kind="value", ref="e1"),
        snapshot=_snapshot(element),
        step_index=56,
        status="ok",
        result_message="读取结果：2026-12-23 16:32:10",
    )
    field = next(iter(memory.fields.values()))
    assert field.status == "verified"
    assert field.value == "2026-12-23 16:32:10"
    assert field.verified_by == "read(kind=value)"
    text = memory.format_for_prompt(page_key=PAGE)
    assert "2026-12-23 16:32:10" in text
    assert "第 56 步确认" in text


def test_sensitive_value_is_masked() -> None:
    """密码字段只记录已填，不保留明文。"""
    memory = TaskMemory()
    element = _input(
        placeholder="密码",
        name="密码",
        label="密码",
        type="password",
    )
    memory.record_write(
        element=element,
        operation="fill",
        value="hogwarts",
        step_index=1,
        page_key=PAGE,
    )
    pending_text = memory.format_for_prompt(page_key=PAGE)
    assert "hogwarts" not in pending_text
    assert "hogwarts" not in str(memory.model_dump())
    memory.reconcile(
        snapshot=_snapshot(
            _input(
                placeholder="密码",
                name="密码",
                label="密码",
                type="password",
                value="hogwarts",
            )
        ),
        step_index=2,
    )
    field = next(iter(memory.fields.values()))
    assert field.status == "masked"
    assert field.value == "***"
    text = memory.format_for_prompt(page_key=PAGE)
    assert "敏感值隐藏" in text
    assert "hogwarts" not in text
    duplicate = memory.duplicate_message(
        action=FillAction(ref="e1", text="hogwarts"),
        element=element,
        page_key=PAGE,
    )
    assert duplicate == ""


def test_cleared_field_is_removed_from_filled_list() -> None:
    """页面值被清空后不再显示为已验证字段。"""
    memory = TaskMemory()
    element = _input()
    memory.record_write(
        element=element,
        operation="fill",
        value="嵌入式",
        step_index=1,
        page_key=PAGE,
    )
    memory.reconcile(
        snapshot=_snapshot(_input(value="嵌入式")),
        step_index=2,
    )
    memory.reconcile(
        snapshot=_snapshot(_input(value="")),
        step_index=3,
    )
    field = next(iter(memory.fields.values()))
    assert field.status == "cleared"
    text = memory.format_for_prompt(page_key=PAGE)
    assert "当前页面已填字段" not in text
    assert (
        memory.duplicate_message(
            action=FillAction(ref="e1", text="嵌入式"),
            element=element,
            page_key=PAGE,
        )
        == ""
    )


def test_page_filters_fields_but_keeps_model_notes() -> None:
    """字段按页面隔离，模型进度记忆跨页面保留。"""
    memory = TaskMemory()
    element = _input()
    memory.record_write(
        element=element,
        operation="fill",
        value="嵌入式",
        step_index=1,
        page_key=PAGE,
    )
    memory.reconcile(
        snapshot=_snapshot(_input(value="嵌入式")),
        step_index=2,
    )
    memory.record_note(text="项目已创建并刷新确认", step_index=29)
    other_text = memory.format_for_prompt(page_key=OTHER_PAGE)
    assert "嵌入式" not in other_text
    assert "项目已创建并刷新确认" in other_text
    assert "模型进度记忆（未验证）" in other_text


def test_model_memory_is_recorded_from_action_result() -> None:
    """动作携带的 memory 字段应进入模型进度记忆。"""
    memory = TaskMemory()
    memory.record_action_result(
        action=FillAction(
            ref="e1",
            text="嵌入式",
            memory="已填写需求名称，尚未提交",
        ),
        snapshot=_snapshot(_input()),
        step_index=1,
        status="ok",
        result_message="",
    )
    assert "已填写需求名称，尚未提交" in memory.format_for_prompt(
        page_key=PAGE
    )
