"""历史步骤压缩。"""

import json

from artemis_web.config.constants import (
    DEFAULT_RECENT_STEPS,
    SENSITIVE_FIELD_MARKERS,
)
from artemis_web.memory.transcript import StepRecord

_OLD_MEMORY_MAX_CHARS = 160
_OLD_MESSAGE_MAX_CHARS = 140
_OLD_VALUE_MAX_CHARS = 80


def _clip(text: str, limit: int) -> str:
    """压缩空白并截断文本。"""
    compact = " ".join(str(text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: max(0, limit - 1)] + "…"


def _is_sensitive_target(step: StepRecord) -> bool:
    """判断旧步骤的目标是否为敏感字段。"""
    target = step.target or {}
    if str(target.get("type", "")).lower() == "password":
        return True
    marker_text = " ".join(
        str(target.get(field, "") or "")
        for field in ("label", "name", "placeholder", "test_id")
    ).lower()
    return any(
        marker.lower() in marker_text
        for marker in SENSITIVE_FIELD_MARKERS
    )


def _describe_target(step: StepRecord) -> str:
    """描述动作目标，避免旧步骤只剩 ref 编号。"""
    target = step.target or {}
    role = str(target.get("role") or target.get("tag") or "")
    name = str(
        target.get("label")
        or target.get("placeholder")
        or target.get("name")
        or ""
    )
    ref = str(
        step.action.get("ref")
        or target.get("ref")
        or ""
    )
    if role and name:
        return f" {role} \"{_clip(name, 40)}\""
    if name:
        return f" \"{_clip(name, 40)}\""
    if role:
        return f" {role}"
    if ref:
        return f" {ref}"
    return ""


def _action_detail(step: StepRecord) -> str:
    """生成动作品类专属的简短参数摘要。"""
    action = step.action
    name = str(action.get("action", "?"))
    sensitive = _is_sensitive_target(step)
    if name in {"fill", "type"}:
        value = str(action.get("text", ""))
        display = "***" if sensitive else _clip(
            value,
            _OLD_VALUE_MAX_CHARS,
        )
        suffix = " submit=true" if action.get("submit") else ""
        return f" = \"{display}\"{suffix}"
    if name == "select":
        value = action.get("value")
        label = action.get("label")
        index = action.get("index")
        if value is not None:
            return f" value=\"{_clip(str(value), 60)}\""
        if label is not None:
            return f" label=\"{_clip(str(label), 60)}\""
        if index is not None:
            return f" index={index}"
        return ""
    if name == "read":
        kind = action.get("kind", "text")
        frame = action.get("frame_index")
        suffix = f" frame={frame}" if frame is not None else ""
        return f" kind={kind}{suffix}"
    if name == "press_key":
        return f" key={action.get('key', '')}"
    if name == "scroll":
        parts = [f"direction={action.get('direction', 'down')}"]
        if action.get("to"):
            parts.append(f"to={action.get('to')}")
        if action.get("delta_y"):
            parts.append(f"delta_y={action.get('delta_y')}")
        if action.get("delta_x"):
            parts.append(f"delta_x={action.get('delta_x')}")
        return " " + " ".join(parts)
    if name == "navigate":
        return f" url={_clip(str(action.get('url', '')), 100)}"
    if name == "wait":
        if action.get("kind", "seconds") == "seconds":
            return f" seconds={action.get('seconds')}"
        return f" kind={action.get('kind')} value={action.get('value', '')}"
    if name in {"batch", "click_sequence"}:
        return " " + _clip(
            json.dumps(action, ensure_ascii=False),
            160,
        )
    if name == "click" and action.get("dialog_text"):
        return f" dialog_text=\"{_clip(str(action.get('dialog_text')), 40)}\""
    return ""


def _summary_line(step: StepRecord) -> str:
    """把较早步骤压缩为保留目标、参数、结果与记忆的一行。"""
    action_name = str(step.action.get("action", "?"))
    line = (
        f"{step.index}. {action_name}"
        f"{_describe_target(step)}"
        f"{_action_detail(step)} → {step.status}"
    )
    message = _clip(step.message, _OLD_MESSAGE_MAX_CHARS)
    if message:
        line += f" {message}"
    memory = str(
        step.memory or step.action.get("memory") or ""
    ).strip()
    if memory:
        line += f" [memory: {_clip(memory, _OLD_MEMORY_MAX_CHARS)}]"
    return line


def compact_transcript(
    steps: list[StepRecord],
    *,
    recent: int = DEFAULT_RECENT_STEPS,
) -> str:
    """把步骤列表压缩为文本。

    最近 ``recent`` 步保留完整动作 JSON，更早的步骤保留目标、关键参数、
    结果与模型记忆的一行摘要，避免填写值与操作意图丢失。

    :param steps: 步骤列表。
    :param recent: 保留完整信息的最近步骤数。
    :return: 压缩后的文本。
    """
    if not steps:
        return ""

    lines: list[str] = []
    split_index = max(0, len(steps) - recent)
    for step in steps[:split_index]:
        lines.append(_summary_line(step))
    for step in steps[split_index:]:
        action_text = json.dumps(step.action, ensure_ascii=False)
        detail = str(step.message).strip()
        memory = str(
            step.memory or step.action.get("memory") or ""
        ).strip()
        memory_part = (
            f" [memory: {_clip(memory, _OLD_MEMORY_MAX_CHARS)}]"
            if memory
            else ""
        )
        lines.append(
            f"{step.index}. {action_text} → {step.status} "
            f"{detail}{memory_part}".strip()
        )
    return "\n".join(lines)
