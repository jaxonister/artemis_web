"""任务完成校验。

在模型输出 ``finish(success)`` 时，用独立的一次模型调用核对
任务目标、执行轨迹与最终页面证据，避免模型在没有执行动作的情况下
直接宣布成功。
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from artemis_web.memory.transcript import StepRecord


class CheckerLlm(Protocol):
    """完成校验器需要的模型能力。"""

    async def complete_json(
        self,
        *,
        system: str,
        user: str,
        images: list[str] | None = None,
    ) -> dict:
        """请求 JSON 结果。"""


@dataclass(slots=True)
class FinishVerdict:
    """完成校验结论。"""

    completed: bool
    reason: str = ""
    missing: list[str] = field(default_factory=list)
    is_infrastructure_error: bool = False


@dataclass(slots=True)
class FormattedSteps:
    """压缩后的执行轨迹文本及其覆盖信息。"""

    text: str
    total_steps: int
    covered_ranges: list[tuple[int, int]]
    coverage: str
    is_compressed: bool = False


_SYSTEM_PROMPT = """你是 Web 自动化任务的完成校验器。
你只依据执行轨迹和当前页面证据判断，不信任 summary 中未被证据支持的说法。

输出 JSON：
{"completed": true, "reason": "判断依据", "missing": ["未完成项"]}

判定规则：
1. 逐项核对任务目标中的每个要求。
2. 只有执行轨迹中有对应动作，或当前页面/读取结果中有对应证据，才算完成。
3. summary 声称完成但轨迹中没有对应动作时，判为未完成。
4. 轨迹出现 Error、失败、内部错误等结果，且目标要求成功结果时，判为未完成。
5. 只读/统计任务必须看到实际读取内容；读取为空判为未完成。
6. 目标要求的页面/元素在站点上确实不存在，且轨迹已明确验证不存在时，可以判定完成。
7. 不要臆测页面内容，只依据提供的轨迹与页面文本。
8. 轨迹过长时以两段式提供：全步骤动作索引按执行顺序列出每一步的动作与状态，
   关键步骤详细证据保留 read/assert/失败恢复/末尾步骤的较完整结果；详细证据
   未展示的中间步骤用省略标记说明。
9. 全步骤动作索引中已执行的动作属于证据，不因该步骤未出现在详细证据段就判定
   未执行；成功动作需结合后续读取、最终页面或 frame 状态共同作为证据。
10. summary 仍不能单独作为完成依据；frame 读取结果与主页面文本同等作为证据；
    缺少明确证据的要求仍判为未完成。
"""


class FinishChecker:
    """用模型核对任务是否真正完成。"""

    def __init__(self, llm: CheckerLlm) -> None:
        self._llm = llm

    async def check(
        self,
        *,
        goal: str,
        summary: str,
        steps: list[StepRecord],
        url: str,
        title: str,
        page_text: str,
        frames_text: str = "",
        total_steps: int | None = None,
        trace_coverage: str = "",
    ) -> FinishVerdict:
        """执行完成校验。

        :param goal: 用户任务目标。
        :param summary: 模型给出的完成说明。
        :param steps: 已执行步骤。
        :param url: 最终页面 URL。
        :param title: 最终页面标题。
        :param page_text: 最终页面可见文本。
        :param frames_text: iframe 元数据与 frame 读取结果证据。
        :param total_steps: 执行轨迹总步数；缺省使用 ``steps`` 长度。
        :param trace_coverage: 送入校验器的轨迹覆盖范围说明；缺省自动推导。
        :return: 校验结论。
        """
        formatted = format_steps_bundle(steps)
        resolved_total = (
            total_steps if total_steps is not None else formatted.total_steps
        )
        coverage = trace_coverage or formatted.coverage
        frame_section = ""
        if str(frames_text or "").strip():
            frame_section = (
                f"iframe/frame 证据：\n{str(frames_text).strip()[:8000]}\n\n"
            )
        user_prompt = (
            f"任务目标：\n{goal}\n\n"
            f"执行轨迹（总步数：{resolved_total}；展示范围：{coverage}）：\n"
            f"{formatted.text}\n\n"
            f"最终页面：\nURL: {url}\n标题: {title}\n"
            f"{frame_section}"
            f"页面文本：\n{page_text[:10000]}\n\n"
            f"模型 summary：\n{summary}\n\n"
            "请判断任务是否真正完成，只输出 JSON。"
        )
        last_error: Exception | None = None
        data: dict[str, Any] | None = None
        # 基础设施错误（超时、网络/连接异常等）自动重试一次相同校验。
        for _attempt in range(2):
            try:
                data = await self._llm.complete_json(
                    system=_SYSTEM_PROMPT,
                    user=user_prompt,
                )
                break
            except Exception as error:  # noqa: BLE001
                last_error = error
        if data is None:
            return FinishVerdict(
                completed=False,
                reason=f"完成校验调用失败：{last_error}",
                is_infrastructure_error=True,
            )
        missing = data.get("missing") or []
        if isinstance(missing, str):
            missing = [missing]
        if not isinstance(missing, list):
            missing = []
        return FinishVerdict(
            completed=bool(data.get("completed")),
            reason=str(data.get("reason", "")),
            missing=[str(item) for item in missing if item],
        )


_DEFAULT_STEP_MESSAGE_LIMIT = 300
_READ_STEP_MESSAGE_LIMIT = 4000
_ELEMENT_SUMMARY_LIMIT = 400
_ELEMENT_SUMMARY_MAX_ITEMS = 12
_ACTION_VALUE_LIMIT = 120
_DETAILS_LIMIT = 300
_HEAD_STEPS = 4
_TAIL_STEPS = 20
_MIN_TAIL_STEPS = 8
_MIN_LINE_CHARS = 80
_COMPRESSED_READ_LIMIT = 2000
_COMPRESSED_NORMAL_LIMIT = 200
_COMPRESSED_ELEMENT_LIMIT = 200
# 两段式轨迹预算：动作索引保证中间步骤可见，详细证据保留关键读取结果。
_ACTION_INDEX_LIMIT = 20000
_EVIDENCE_TEXT_LIMIT = 30000
_TOTAL_TEXT_LIMIT = _ACTION_INDEX_LIMIT + _EVIDENCE_TEXT_LIMIT
_FULL_TEXT_LIMIT = _TOTAL_TEXT_LIMIT
_ACTION_SUMMARY_LIMIT = 120
_ACTION_DETAILS_LIMIT = 200
_ACTION_INDEX_PROFILES: tuple[tuple[int, int], ...] = (
    (_ACTION_SUMMARY_LIMIT, _ACTION_VALUE_LIMIT),
    (60, 60),
    (30, 30),
    (0, 20),
    (0, 8),
)


@dataclass(slots=True)
class _StepEntry:
    """单步压缩结果及优先级标记。"""

    position: int
    text: str
    is_key: bool
    action_name: str
    status: str


def _truncate_head(text: str, limit: int) -> str:
    """保留文本开头，超长时截断并加省略号。"""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    if limit == 1:
        return "…"
    return text[: limit - 1] + "…"


def _truncate_keep_ends(text: str, limit: int) -> str:
    """超长文本保留首尾，避免读取结果末尾的金额/状态证据被截断。"""
    if limit <= 0:
        return ""
    if len(text) <= limit:
        return text
    marker = " …（中间省略）… "
    if limit <= len(marker) + 4:
        return _truncate_head(text, limit)
    remaining = limit - len(marker)
    head_length = max(1, int(remaining * 0.65))
    tail_length = max(1, remaining - head_length)
    return text[:head_length] + marker + text[-tail_length:]


def _brief_value(value: Any, *, limit: int = _ACTION_VALUE_LIMIT) -> str:
    """压缩单个动作字段值，避免长文本占满轨迹。"""
    text = " ".join(str(value).split())
    return _truncate_head(text, limit)


def _render_step_entry(
    step: StepRecord,
    *,
    position: int,
    prev_status: str = "",
    read_limit: int = _READ_STEP_MESSAGE_LIMIT,
    normal_limit: int = _DEFAULT_STEP_MESSAGE_LIMIT,
    element_limit: int = _ELEMENT_SUMMARY_LIMIT,
) -> _StepEntry:
    """压缩单步为一行轨迹文本。"""
    action = step.action or {}
    action_name = str(action.get("action", "unknown"))
    details: list[str] = [action_name]
    if action_name == "batch":
        sub_actions = []
        for sub in action.get("steps", []) or []:
            if not isinstance(sub, dict):
                continue
            sub_actions.append(
                " ".join(
                    str(part)
                    for part in (
                        _brief_value(sub.get("action", "")),
                        _brief_value(sub.get("ref", "")),
                        _brief_value(sub.get("text", "")),
                    )
                    if part
                )
            )
        details.append("[" + " -> ".join(sub_actions) + "]")
    else:
        for key in (
            "ref",
            "input_ref",
            "text",
            "value",
            "url",
            "key",
            "kind",
            "operation",
        ):
            value = action.get(key)
            if value not in (None, ""):
                details.append(f"{key}={_brief_value(value)}")
    details_text = _truncate_head(" ".join(details), _DETAILS_LIMIT)
    message_limit = (
        read_limit if action_name == "read" else normal_limit
    )
    raw_message = " ".join((step.message or "").split())
    if action_name == "read":
        message = _truncate_keep_ends(raw_message, message_limit)
    else:
        message = _truncate_head(raw_message, message_limit)
    visible: list[str] = []
    for element in step.elements or []:
        value = str(
            element.get("name")
            or element.get("text")
            or element.get("value")
            or ""
        ).strip()
        if value and value not in visible:
            visible.append(value)
        if len(visible) >= _ELEMENT_SUMMARY_MAX_ITEMS:
            break
    element_summary = _truncate_head(
        " | ".join(visible),
        element_limit,
    )
    number = step.index or position
    line = (
        f"{number}. {details_text} "
        f"[{step.status}] {message}"
    )
    if element_summary:
        line += f" | 页面元素: {element_summary}"
    is_key = (
        action_name in {"read", "assert"}
        or step.status == "error"
        or (prev_status == "error" and step.status != "error")
    )
    return _StepEntry(
        position=position,
        text=line,
        is_key=is_key,
        action_name=action_name,
        status=step.status,
    )


def _render_action_index_entry(
    step: StepRecord,
    *,
    position: int,
    summary_limit: int = _ACTION_SUMMARY_LIMIT,
    value_limit: int = _ACTION_VALUE_LIMIT,
) -> str:
    """把单步渲染为动作索引中的一行（保留动作与目标，摘要简短）。"""
    action = step.action or {}
    action_name = str(action.get("action", "unknown"))
    details: list[str] = [action_name]
    if action_name == "batch":
        sub_actions = []
        for sub in action.get("steps", []) or []:
            if not isinstance(sub, dict):
                continue
            sub_actions.append(
                " ".join(
                    str(part)
                    for part in (
                        _brief_value(
                            sub.get("action", ""),
                            limit=value_limit,
                        ),
                        _brief_value(sub.get("ref", ""), limit=value_limit),
                        _brief_value(
                            sub.get("text", ""),
                            limit=value_limit,
                        ),
                    )
                    if part
                )
            )
        details.append("[" + " -> ".join(sub_actions) + "]")
    else:
        for key in (
            "ref",
            "input_ref",
            "from_ref",
            "to_ref",
            "text",
            "value",
            "url",
            "key",
            "kind",
            "operation",
        ):
            value = action.get(key)
            if value not in (None, ""):
                details.append(
                    f"{key}={_brief_value(value, limit=value_limit)}"
                )
    details_text = _truncate_head(
        " ".join(details),
        _ACTION_DETAILS_LIMIT,
    )
    raw_message = " ".join((step.message or "").split())
    summary = (
        _truncate_head(raw_message, summary_limit)
        if summary_limit > 0
        else ""
    )
    number = step.index or position
    line = f"{number}. {details_text} [{step.status}]"
    if summary:
        line += f" {summary}"
    return line


def _build_action_index(
    steps: list[StepRecord],
    *,
    limit: int,
) -> tuple[str, bool]:
    """构建全步骤动作索引；超预算时优先压缩摘要而不丢失动作行。"""
    total = len(steps)
    header = f"全步骤动作索引（共 {total} 步，按执行顺序）："
    is_compressed = False
    text = header
    for profile_index, (summary_limit, value_limit) in enumerate(
        _ACTION_INDEX_PROFILES
    ):
        lines = [header]
        for position, step in enumerate(steps, start=1):
            lines.append(
                _render_action_index_entry(
                    step,
                    position=position,
                    summary_limit=summary_limit,
                    value_limit=value_limit,
                )
            )
        text = "\n".join(lines)
        if profile_index > 0:
            is_compressed = True
        if len(text) <= limit:
            return text, is_compressed
    # 极端超长轨迹下退化为极简动作行，尽量保留全部动作编号与目标。
    lines = [header]
    for position, step in enumerate(steps, start=1):
        action = step.action or {}
        action_name = str(action.get("action", "unknown"))
        target = str(
            action.get("ref") or action.get("input_ref") or ""
        )
        number = step.index or position
        line = f"{number}. {action_name}"
        if target:
            line += f" {target}"
        line += f" [{step.status}]"
        lines.append(line)
    text = "\n".join(lines)
    if len(text) > limit:
        text = text[: max(0, limit)]
    return text, True


def _omission_marker(start: int, end: int, total: int) -> str:
    """生成明确的中部省略标记。"""
    if start == end:
        range_text = f"第 {start} 步"
    else:
        range_text = f"第 {start}–{end} 步"
    return (
        f"...（省略{range_text}，共 {total} 步，"
        "完整轨迹见 trace）..."
    )


def _compose_steps(
    *,
    positions: set[int],
    line_map: dict[int, str],
    total: int,
    header: str,
) -> str:
    """按原始顺序拼接选中步骤，并在缺口插入省略标记。"""
    ordered = sorted(positions)
    parts: list[str] = [header]
    if not ordered:
        parts.append(_omission_marker(1, total, total))
        return "\n".join(parts)
    previous = 0
    for position in ordered:
        if position > previous + 1:
            parts.append(_omission_marker(previous + 1, position - 1, total))
        parts.append(line_map[position])
        previous = position
    if previous < total:
        parts.append(_omission_marker(previous + 1, total, total))
    return "\n".join(parts)


def _covered_ranges(positions: set[int]) -> list[tuple[int, int]]:
    """把选中的步骤序号合并成连续区间。"""
    ranges: list[tuple[int, int]] = []
    for position in sorted(positions):
        if ranges and position == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], position)
        else:
            ranges.append((position, position))
    return ranges


def _coverage_text(
    *,
    ranges: list[tuple[int, int]],
    total: int,
    is_compressed: bool,
) -> str:
    """生成展示范围说明。"""
    if not ranges:
        return f"未展示步骤（共 {total} 步）"
    if ranges == [(1, total)]:
        return (
            f"第 1–{total} 步（完整）"
            if total > 1
            else "第 1 步（完整）"
        )
    parts = [
        f"{start}–{end}" if start != end else str(start)
        for start, end in ranges
    ]
    prefix = "第 " + "、".join(parts) + " 步"
    if is_compressed:
        prefix += f"（已压缩，共 {total} 步）"
    return prefix


def _ensure_fit(
    *,
    selected: set[int],
    line_map: dict[int, str],
    total: int,
    header: str,
    limit: int,
    protected: set[int],
) -> tuple[set[int], str]:
    """兜底压缩选中行长度，确保总输出不超过 limit。"""
    composed = _compose_steps(
        positions=selected,
        line_map=line_map,
        total=total,
        header=header,
    )
    while len(composed) > limit:
        overhead = len(composed) - sum(
            len(line_map[position]) for position in selected
        )
        available = limit - overhead
        current_total = sum(
            len(line_map[position]) for position in selected
        )
        if available <= 0 or current_total <= available:
            break
        ratio = max(0.1, (available / current_total) * 0.97)
        changed = False
        for position in sorted(selected):
            old_line = line_map[position]
            if len(old_line) <= _MIN_LINE_CHARS:
                continue
            target_length = max(
                _MIN_LINE_CHARS,
                int(len(old_line) * ratio),
            )
            if target_length >= len(old_line):
                continue
            new_line = _truncate_keep_ends(old_line, target_length)
            if new_line != old_line:
                line_map[position] = new_line
                changed = True
        if not changed:
            break
        composed = _compose_steps(
            positions=selected,
            line_map=line_map,
            total=total,
            header=header,
        )
    if len(composed) > limit:
        droppable = [
            position
            for position in sorted(selected, reverse=True)
            if position not in protected
        ]
        for position in droppable:
            if len(composed) <= limit:
                break
            selected.discard(position)
            composed = _compose_steps(
                positions=selected,
                line_map=line_map,
                total=total,
                header=header,
            )
    if len(composed) > limit:
        composed = composed[: max(0, limit)]
    return selected, composed


def format_steps_bundle(
    steps: list[StepRecord],
    *,
    limit: int = _FULL_TEXT_LIMIT,
) -> FormattedSteps:
    """把执行步骤压缩成两段式校验文本并返回覆盖信息。

    输出分为两部分：1）全步骤动作索引：按执行顺序为每一步保留动作名、
    目标与状态及简短结果摘要（batch 展开子动作），保证压缩时中间步骤仍
    可见；2）关键步骤详细证据：read/assert/失败恢复/末尾步骤保留较完整
    结果（read 超长保留首尾），未展示步骤以省略标记说明。动作索引与
    详细证据分别受 ``_ACTION_INDEX_LIMIT`` 与 ``_EVIDENCE_TEXT_LIMIT``
    约束，总长度不超过 ``limit``（默认两段预算之和）。

    :param steps: 执行步骤。
    :param limit: 最大字符数。
    :return: 压缩文本与覆盖信息。
    """
    total = len(steps)
    if total == 0:
        return FormattedSteps(
            text="轨迹总步数：0",
            total_steps=0,
            covered_ranges=[],
            coverage="无步骤",
            is_compressed=False,
        )
    total_limit = max(1, int(limit)) if limit else _TOTAL_TEXT_LIMIT
    action_limit = min(
        _ACTION_INDEX_LIMIT,
        max(1, total_limit * _ACTION_INDEX_LIMIT // _TOTAL_TEXT_LIMIT),
    )
    action_index_text, action_index_compressed = _build_action_index(
        steps,
        limit=action_limit,
    )
    evidence_limit = min(
        _EVIDENCE_TEXT_LIMIT,
        max(0, total_limit - len(action_index_text) - 2),
    )

    entries: list[_StepEntry] = []
    previous_status = ""
    for position, step in enumerate(steps, start=1):
        entries.append(
            _render_step_entry(
                step,
                position=position,
                prev_status=previous_status,
            )
        )
        previous_status = step.status
    line_map = {entry.position: entry.text for entry in entries}
    all_positions = set(line_map)
    header = f"关键步骤详细证据（共 {total} 步）："

    def _compose_detail(selected_positions: set[int]) -> str:
        return _compose_steps(
            positions=selected_positions,
            line_map=line_map,
            total=total,
            header=header,
        )

    tail_count = min(_TAIL_STEPS, total)
    tail_positions = (
        list(range(total - tail_count + 1, total + 1))
        if tail_count > 0
        else []
    )
    selected = set(tail_positions)
    is_line_compressed = False

    def _compress_lines(positions: set[int]) -> None:
        nonlocal is_line_compressed
        for position in positions:
            entry = entries[position - 1]
            step = steps[position - 1]
            prev_status = (
                steps[position - 2].status if position >= 2 else ""
            )
            compressed = _render_step_entry(
                step,
                position=position,
                prev_status=prev_status,
                read_limit=_COMPRESSED_READ_LIMIT,
                normal_limit=_COMPRESSED_NORMAL_LIMIT,
                element_limit=_COMPRESSED_ELEMENT_LIMIT,
            )
            line_map[position] = compressed.text
            is_line_compressed = True

    composed = _compose_detail(selected)
    if len(composed) > evidence_limit:
        _compress_lines(selected)
        composed = _compose_detail(selected)
    if len(composed) > evidence_limit and len(tail_positions) > _MIN_TAIL_STEPS:
        min_tail_count = min(_MIN_TAIL_STEPS, total)
        tail_positions = list(range(total - min_tail_count + 1, total + 1))
        selected = set(tail_positions)
        composed = _compose_detail(selected)
    protected = set(tail_positions[-_MIN_TAIL_STEPS:])
    if len(composed) > evidence_limit:
        selected, composed = _ensure_fit(
            selected=selected,
            line_map=line_map,
            total=total,
            header=header,
            limit=evidence_limit,
            protected=protected,
        )

    # 关键证据仅按动作类型与状态分类：失败/恢复优先，其次 read/assert。
    error_positions: list[int] = []
    read_assert_positions: list[int] = []
    for entry in entries:
        if not entry.is_key or entry.position in selected:
            continue
        prev_status = (
            steps[entry.position - 2].status
            if entry.position >= 2
            else ""
        )
        is_error_or_recovery = entry.status == "error" or (
            prev_status == "error" and entry.status != "error"
        )
        if is_error_or_recovery:
            error_positions.append(entry.position)
        else:
            read_assert_positions.append(entry.position)
    key_order = [
        *error_positions,
        *sorted(read_assert_positions, reverse=True),
    ]
    for position in key_order:
        tentative = selected | {position}
        candidate_text = _compose_detail(tentative)
        if len(candidate_text) <= evidence_limit:
            selected = tentative
            composed = candidate_text

    if len(composed) > evidence_limit:
        selected, composed = _ensure_fit(
            selected=selected,
            line_map=line_map,
            total=total,
            header=header,
            limit=evidence_limit,
            protected=protected,
        )

    ranges = _covered_ranges(selected)
    evidence_compressed = (
        selected != all_positions or is_line_compressed
    )
    evidence_coverage = _coverage_text(
        ranges=ranges,
        total=total,
        is_compressed=selected != all_positions,
    )
    action_range = (
        f"第 1–{total} 步" if total > 1 else "第 1 步"
    )
    coverage = (
        f"动作索引覆盖{action_range}（完整）；"
        f"详细证据展示{evidence_coverage}"
    )
    is_compressed = action_index_compressed or evidence_compressed
    text = f"{action_index_text}\n\n{composed}"
    if len(text) > total_limit:
        text = text[:total_limit]
    return FormattedSteps(
        text=text,
        total_steps=total,
        covered_ranges=ranges,
        coverage=coverage,
        is_compressed=is_compressed,
    )


def format_steps(
    steps: list[StepRecord],
    *,
    limit: int = _FULL_TEXT_LIMIT,
) -> str:
    """返回压缩后的执行轨迹文本，保持既有调用签名兼容。

    :param steps: 执行步骤。
    :param limit: 最大字符数。
    :return: 轨迹文本（不超过 ``limit``）。
    """
    return format_steps_bundle(steps, limit=limit).text
