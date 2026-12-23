"""任务字段与进度记忆。

根据动作结果、页面快照与读取结果维护当前任务已填字段、未生效尝试
和模型写入的进度记忆，避免历史压缩或视口滚动后重复填写。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from artemis_web.config.constants import (
    DEFAULT_TASK_MEMORY_ATTEMPTS,
    DEFAULT_TASK_MEMORY_NOTES,
    DEFAULT_TASK_MEMORY_VALUE_MAX_CHARS,
    SENSITIVE_FIELD_MARKERS,
)
from artemis_web.drivers.types import ElementDescriptor, PageSnapshot
from artemis_web.llm.schemas import (
    Action,
    BatchAction,
    CheckAction,
    ClearAction,
    ClickSequenceAction,
    FillAction,
    FocusAndClearAction,
    ReadAction,
    SelectAction,
    TypeAction,
)

_READ_RESULT_PREFIX = "读取结果："


class FieldMemory(BaseModel):
    """单个字段的填写状态。"""

    key: str
    page_key: str = ""
    frame_index: int = 0
    label: str = ""
    kind: Literal["value", "checked"] = "value"
    operation: str = ""
    value: str = ""
    pending_value: str = ""
    status: Literal[
        "pending",
        "verified",
        "masked",
        "not_persisted",
        "cleared",
    ] = "pending"
    fill_step: int = 0
    verified_step: int = 0
    verified_by: str = ""
    sensitive: bool = False


class FieldAttempt(BaseModel):
    """一次未生效的字段写入尝试。"""

    key: str
    page_key: str = ""
    label: str = ""
    step: int = 0
    attempted_value: str = ""
    actual_value: str = ""
    reason: str = ""


class ProgressNote(BaseModel):
    """模型写入的进度记忆，仅作参考。"""

    step: int
    text: str = ""


class TaskMemory(BaseModel):
    """任务进度记忆，保存字段状态、失败尝试与模型进度笔记。"""

    fields: dict[str, FieldMemory] = Field(default_factory=dict)
    attempts: list[FieldAttempt] = Field(default_factory=list)
    notes: list[ProgressNote] = Field(default_factory=list)

    @staticmethod
    def field_key(element: ElementDescriptor, page_key: str) -> str:
        """生成字段稳定键：页面 + frame + 语义名称。

        :param element: 目标元素。
        :param page_key: 当前页面 URL。
        :return: 字段键。
        """
        semantic = (
            element.test_id
            or element.label
            or element.placeholder
            or element.xpath
            or element.css_path
            or element.ref
        )
        return f"{page_key}|{element.frame_index}|{semantic}"

    @staticmethod
    def field_label(element: ElementDescriptor) -> str:
        """返回字段展示名称。"""
        label = (
            element.label
            or element.placeholder
            or element.name
            or element.test_id
            or element.ref
        )
        return " ".join(label.split())[:40]

    @staticmethod
    def is_sensitive(element: ElementDescriptor) -> bool:
        """判断字段是否包含敏感信息。"""
        if (element.type or "").lower() == "password":
            return True
        marker_text = " ".join(
            (
                element.label,
                element.name,
                element.placeholder,
                element.test_id,
            )
        ).lower()
        return any(
            marker.lower() in marker_text
            for marker in SENSITIVE_FIELD_MARKERS
        )

    @staticmethod
    def _clip(text: str, limit: int) -> str:
        """把多行文本压缩为单行并截断。"""
        compact = " ".join(str(text or "").split())
        if len(compact) <= limit:
            return compact
        return compact[: max(0, limit - 1)] + "…"

    def record_write(
        self,
        *,
        element: ElementDescriptor,
        operation: str,
        value: str,
        step_index: int,
        page_key: str,
        kind: Literal["value", "checked"] = "value",
    ) -> None:
        """记录一次字段写入，等待后续快照或读取确认。"""
        key = self.field_key(element, page_key)
        sensitive = self.is_sensitive(element)
        stored_value = "***" if sensitive else value
        field = FieldMemory(
            key=key,
            page_key=page_key,
            frame_index=element.frame_index,
            label=self.field_label(element),
            kind=kind,
            operation=operation,
            pending_value=stored_value,
            status="pending",
            fill_step=step_index,
            sensitive=sensitive,
        )
        self.fields[key] = field

    def record_clear(
        self,
        *,
        element: ElementDescriptor,
        page_key: str,
    ) -> None:
        """记录清空字段。"""
        key = self.field_key(element, page_key)
        self.fields.pop(key, None)

    def record_read_value(
        self,
        *,
        element: ElementDescriptor,
        value: str,
        step_index: int,
        page_key: str,
    ) -> None:
        """记录 read(kind=value) 读回的值。"""
        key = self.field_key(element, page_key)
        sensitive = self.is_sensitive(element)
        field = self.fields.get(key)
        if not value:
            if field is not None:
                field.status = "cleared"
                field.value = ""
                field.verified_step = step_index
            return
        if field is None:
            field = FieldMemory(
                key=key,
                page_key=page_key,
                frame_index=element.frame_index,
                label=self.field_label(element),
                kind="value",
                operation="read",
                sensitive=sensitive,
            )
            self.fields[key] = field
        field.sensitive = sensitive
        field.value = "***" if sensitive else value
        field.pending_value = ""
        field.status = "masked" if sensitive else "verified"
        field.verified_step = step_index
        field.verified_by = "read(kind=value)"

    def record_note(self, *, text: str, step_index: int) -> None:
        """记录模型输出的 memory 文本。"""
        if not str(text or "").strip():
            return
        self.notes.append(
            ProgressNote(
                step=step_index,
                text=self._clip(text, 500),
            )
        )
        self.notes = self.notes[-DEFAULT_TASK_MEMORY_NOTES:]

    def _append_attempt(
        self,
        *,
        field: FieldMemory,
        attempted_value: str,
        actual_value: str,
        reason: str,
    ) -> None:
        self.attempts.append(
            FieldAttempt(
                key=field.key,
                page_key=field.page_key,
                label=field.label,
                step=field.fill_step,
                attempted_value=attempted_value,
                actual_value=actual_value,
                reason=reason,
            )
        )
        self.attempts = self.attempts[-DEFAULT_TASK_MEMORY_ATTEMPTS:]

    def _mark_not_persisted(
        self,
        *,
        field: FieldMemory,
        attempted_value: str,
        actual_value: str,
        reason: str,
    ) -> None:
        field.status = "not_persisted"
        field.value = ""
        field.pending_value = ""
        field.verified_step = 0
        field.verified_by = ""
        self._append_attempt(
            field=field,
            attempted_value=attempted_value,
            actual_value=actual_value,
            reason=reason,
        )

    def reconcile(
        self,
        *,
        snapshot: PageSnapshot,
        step_index: int,
    ) -> None:
        """用当前快照校准字段状态。

        只在字段仍出现在当前快照时更新，避免视口外字段被误判为空。
        """
        page_key = snapshot.url
        elements = {
            self.field_key(element, page_key): element
            for element in snapshot.elements
        }
        for field in self.fields.values():
            if field.page_key != page_key:
                continue
            element = elements.get(field.key)
            if element is None:
                continue
            if field.status == "pending":
                self._reconcile_pending(
                    field=field,
                    element=element,
                    step_index=step_index,
                )
            elif field.status in {"verified", "masked"}:
                self._reconcile_verified(
                    field=field,
                    element=element,
                    step_index=step_index,
                )

    def _reconcile_pending(
        self,
        *,
        field: FieldMemory,
        element: ElementDescriptor,
        step_index: int,
    ) -> None:
        if field.sensitive:
            if element.value:
                field.status = "masked"
                field.value = "***"
                field.pending_value = ""
                field.verified_step = step_index
                field.verified_by = "snapshot"
            else:
                self._mark_not_persisted(
                    field=field,
                    attempted_value="***",
                    actual_value="",
                    reason="填写后字段值为空",
                )
            return
        if field.kind == "checked":
            expected_checked = field.pending_value == "checked"
            actual_text = "已勾选" if element.checked else "未勾选"
            if element.checked == expected_checked:
                field.status = "verified"
                field.value = actual_text
                field.pending_value = ""
                field.verified_step = step_index
                field.verified_by = "snapshot"
            else:
                self._mark_not_persisted(
                    field=field,
                    attempted_value=(
                        "已勾选" if expected_checked else "未勾选"
                    ),
                    actual_value=actual_text,
                    reason="勾选状态未生效",
                )
            return
        actual = element.value
        if actual:
            field.status = "verified"
            field.value = actual
            field.pending_value = ""
            field.verified_step = step_index
            field.verified_by = "snapshot"
        else:
            self._mark_not_persisted(
                field=field,
                attempted_value=field.pending_value,
                actual_value="",
                reason="填写后字段值为空",
            )

    def _reconcile_verified(
        self,
        *,
        field: FieldMemory,
        element: ElementDescriptor,
        step_index: int,
    ) -> None:
        if field.sensitive:
            if not element.value:
                field.status = "cleared"
                field.value = ""
                field.verified_step = 0
            return
        if field.kind == "checked":
            actual_text = "已勾选" if element.checked else "未勾选"
            if actual_text != field.value:
                field.value = actual_text
                field.verified_step = step_index
                field.verified_by = "snapshot"
            return
        actual = element.value
        if not actual:
            field.status = "cleared"
            field.value = ""
            field.verified_step = 0
            field.verified_by = ""
            return
        if actual != field.value:
            field.value = actual
            field.verified_step = step_index
            field.verified_by = "snapshot"

    def duplicate_message(
        self,
        *,
        action: Action,
        element: ElementDescriptor | None,
        page_key: str,
    ) -> str:
        """判断是否为同字段同值重复写入，返回跳过说明。"""
        if element is None:
            return ""
        if isinstance(action, (FillAction, TypeAction)):
            if isinstance(action, FillAction) and action.submit:
                return ""
            if action.text == "":
                return ""
            expected = action.text
            operation = action.action
        elif isinstance(action, SelectAction):
            if action.value is None:
                return ""
            expected = action.value
            operation = "select"
        elif isinstance(action, CheckAction):
            expected = "已勾选" if action.checked else "未勾选"
            operation = "check"
        else:
            return ""
        key = self.field_key(element, page_key)
        field = self.fields.get(key)
        if (
            field is None
            or field.page_key != page_key
            or field.sensitive
            or field.status != "verified"
            or field.value != expected
        ):
            return ""
        return (
            f"已跳过重复填写：字段“{field.label}”当前已是目标值，"
            f"无需再次 {operation}（第 {field.verified_step} 步已确认）"
        )

    def record_action_result(
        self,
        *,
        action: Action,
        snapshot: PageSnapshot,
        step_index: int,
        status: str,
        result_message: str,
        skipped: bool = False,
    ) -> None:
        """在动作执行后更新字段记忆。

        :param action: 当前动作。
        :param snapshot: 动作执行前的页面快照。
        :param step_index: 当前步骤序号。
        :param status: 动作状态（ok/error）。
        :param result_message: 动作结果文本。
        :param skipped: 是否因重复填写被跳过。
        """
        memory_text = str(getattr(action, "memory", "") or "").strip()
        if memory_text:
            self.record_note(text=memory_text, step_index=step_index)
        if status != "ok" or skipped:
            return
        page_key = snapshot.url
        elements = {element.ref: element for element in snapshot.elements}
        if isinstance(action, ReadAction):
            if action.kind == "value" and action.ref:
                element = elements.get(action.ref)
                if (
                    element is not None
                    and result_message.startswith(_READ_RESULT_PREFIX)
                ):
                    value = result_message[len(_READ_RESULT_PREFIX) :]
                    self.record_read_value(
                        element=element,
                        value=value,
                        step_index=step_index,
                        page_key=page_key,
                    )
            return
        for element, operation, value, kind in self._iter_writes(
            action=action,
            elements=elements,
        ):
            if operation == "clear":
                self.record_clear(element=element, page_key=page_key)
                continue
            self.record_write(
                element=element,
                operation=operation,
                value=value,
                step_index=step_index,
                page_key=page_key,
                kind=kind,
            )

    def _iter_writes(
        self,
        *,
        action: Action,
        elements: dict[str, ElementDescriptor],
    ) -> list[tuple[ElementDescriptor, str, str, Literal["value", "checked"]]]:
        writes: list[
            tuple[ElementDescriptor, str, str, Literal["value", "checked"]]
        ] = []
        if isinstance(action, BatchAction):
            for step in action.steps:
                ref = getattr(step, "ref", None)
                element = elements.get(ref) if ref else None
                if element is None:
                    continue
                writes.extend(
                    self._iter_writes(
                        action=step,  # type: ignore[arg-type]
                        elements=elements,
                    )
                )
            return writes
        if isinstance(action, ClickSequenceAction):
            for step in action.steps:
                if not step.ref:
                    continue
                element = elements.get(step.ref)
                if element is None:
                    continue
                if step.action == "fill":
                    writes.append((element, "fill", step.text, "value"))
                elif step.action == "type":
                    writes.append((element, "type", step.text, "value"))
            return writes
        ref = getattr(action, "ref", None)
        element = elements.get(ref) if ref else None
        if element is None:
            return writes
        if isinstance(action, FillAction):
            writes.append((element, "fill", action.text, "value"))
        elif isinstance(action, TypeAction):
            writes.append((element, "type", action.text, "value"))
        elif isinstance(action, ClearAction):
            writes.append((element, "clear", "", "value"))
        elif isinstance(action, FocusAndClearAction):
            writes.append((element, "clear", "", "value"))
        elif isinstance(action, SelectAction):
            value = (
                action.value
                if action.value is not None
                else action.label
                if action.label is not None
                else f"index:{action.index}"
            )
            writes.append((element, "select", str(value), "value"))
        elif isinstance(action, CheckAction):
            writes.append(
                (
                    element,
                    "check",
                    "checked" if action.checked else "unchecked",
                    "checked",
                )
            )
        return writes

    def format_for_prompt(self, *, page_key: str) -> str:
        """生成注入提示词的任务记忆文本。"""
        fields = [
            field
            for field in self.fields.values()
            if field.page_key == page_key
        ]
        lines: list[str] = []
        verified = [
            field
            for field in fields
            if field.status in {"verified", "masked"}
        ]
        if verified:
            lines.append("当前页面已填字段（已验证）：")
            for field in sorted(
                verified,
                key=lambda item: (
                    item.verified_step or item.fill_step,
                    item.label,
                ),
            ):
                display = (
                    "***（已填，敏感值隐藏）"
                    if field.sensitive
                    else self._clip(
                        field.value,
                        DEFAULT_TASK_MEMORY_VALUE_MAX_CHARS,
                    )
                )
                step = field.verified_step or field.fill_step
                lines.append(
                    f"- {self._clip(field.label, 30)} = {display}"
                    f"（第 {step} 步确认）"
                )
        pending = [
            field for field in fields if field.status == "pending"
        ]
        if pending:
            lines.append("待确认字段：")
            for field in pending:
                lines.append(
                    f"- {self._clip(field.label, 30)}："
                    f"第 {field.fill_step} 步已提交写入，等待确认"
                )
        attempts = [
            attempt
            for attempt in self.attempts
            if attempt.page_key == page_key
        ][-5:]
        if attempts:
            lines.append("未生效尝试（不要重复同样方式）：")
            for attempt in attempts:
                lines.append(
                    f"- 第 {attempt.step} 步 {self._clip(attempt.label, 30)}"
                    f" 写入“{self._clip(attempt.attempted_value, 60)}”，"
                    f"实际“{self._clip(attempt.actual_value, 60)}”"
                    f"（{attempt.reason}）"
                )
        if self.notes:
            lines.append("模型进度记忆（未验证）：")
            for note in self.notes[-5:]:
                lines.append(
                    f"- 第 {note.step} 步：{self._clip(note.text, 240)}"
                )
        return "\n".join(lines)
