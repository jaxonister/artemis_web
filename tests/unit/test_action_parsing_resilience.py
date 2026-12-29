"""动作解析精简错误、归一化、batch 拆单与解析熔断单元测试。"""

import pytest

from artemis_web.agents.flash.runner import (
    ActionParseCircuitOpen,
    FlashRunner,
)
from artemis_web.drivers.types import PageSnapshot
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import (
    ClickAction,
    FinishAction,
    NavigateAction,
    ScrollAction,
    WaitAction,
    parse_action,
    parse_actions,
)


def test_parse_error_is_concise_chinese() -> None:
    """解析错误应为简短中文，指出字段与正确写法，而非整段 union 列表。"""
    with pytest.raises(ActionParseError) as exc_info:
        parse_action({"action": "click"})
    message = str(exc_info.value)
    assert "click" in message
    assert "ref" in message
    assert "缺少必填字段" in message
    assert '{"action": "click", "ref": "e1"}' in message
    assert len(message) < 200
    assert "union_tag" not in message
    assert "Input tag" not in message


def test_parse_error_for_literal_lists_allowed_values() -> None:
    """枚举值错误应给出允许值。"""
    with pytest.raises(ActionParseError) as exc_info:
        parse_action({"action": "scroll", "direction": "sideways"})
    message = str(exc_info.value)
    assert "direction" in message
    assert "up" in message and "down" in message
    assert "允许值" in message


def test_parse_error_for_unknown_action_lists_allowed_actions() -> None:
    """未知动作应给出允许动作列表，但仍保持单行精简。"""
    with pytest.raises(ActionParseError) as exc_info:
        parse_action({"action": "teleport"})
    message = str(exc_info.value)
    assert "不支持的动作" in message
    assert "click/fill" in message
    assert len(message) < 700


def test_normalize_scroll_bottom_and_top() -> None:
    """scroll direction=bottom/top 应转换为 direction + to。"""
    bottom = parse_action({"action": "scroll", "direction": "bottom"})
    assert isinstance(bottom, ScrollAction)
    assert bottom.direction == "down"
    assert bottom.to == "bottom"

    top = parse_action({"action": "scroll", "direction": "top"})
    assert isinstance(top, ScrollAction)
    assert top.direction == "up"
    assert top.to == "top"


def test_normalize_scroll_direction_to_with_to() -> None:
    """scroll direction=to + to=bottom/top 应转换为合法 direction。"""
    action = parse_action(
        {"action": "scroll", "direction": "to", "to": "bottom"}
    )
    assert isinstance(action, ScrollAction)
    assert action.direction == "down"
    assert action.to == "bottom"


def test_normalize_wait_numeric_value_to_seconds() -> None:
    """wait kind=seconds 的数字 value 应转为 seconds 并移除 value。"""
    action = parse_action(
        {"action": "wait", "kind": "seconds", "value": 2}
    )
    assert isinstance(action, WaitAction)
    assert action.seconds == 2.0
    assert action.value is None


def test_normalize_select_value_missing_with_label() -> None:
    """select by=value 缺 value 但有 label 时应改为 by=label。"""
    action = parse_action(
        {
            "action": "select",
            "ref": "e1",
            "by": "value",
            "value": None,
            "label": "张三",
        }
    )
    assert action.by == "label"
    assert action.label == "张三"


def test_normalize_select_blank_value_with_label() -> None:
    """空白 value 视为空，并结合 label 归一化为 by=label。"""
    action = parse_action(
        {
            "action": "select",
            "ref": "e1",
            "by": "value",
            "value": "   ",
            "label": "张三",
        }
    )
    assert action.by == "label"
    assert action.label == "张三"


def test_normalize_select_label_missing_with_value() -> None:
    """select by=label 缺 label 但有 value 时应把 value 作为 label。"""
    action = parse_action(
        {
            "action": "select",
            "ref": "e1",
            "by": "label",
            "label": " ",
            "value": "张三",
        }
    )
    assert action.by == "label"
    assert action.label == "张三"


def test_normalize_select_default_by_uses_label() -> None:
    """select 省略 by 默认按 value，缺 value 时应归一到 label。"""
    action = parse_action(
        {"action": "select", "ref": "e1", "label": "张三"}
    )
    assert action.by == "label"
    assert action.label == "张三"


def test_select_normalization_does_not_guess_ambiguous_fields() -> None:
    """两个字段都提供或都为空时保持原样，交给执行阶段报错。"""
    both = parse_action(
        {
            "action": "select",
            "ref": "e1",
            "by": "value",
            "value": "1",
            "label": "张三",
        }
    )
    assert both.by == "value"
    assert both.value == "1"
    assert both.label == "张三"

    neither = parse_action(
        {"action": "select", "ref": "e1", "by": "value"}
    )
    assert neither.by == "value"
    assert neither.value is None
    assert neither.label is None

    reverse_both = parse_action(
        {
            "action": "select",
            "ref": "e1",
            "by": "label",
            "value": "1",
            "label": "张三",
        }
    )
    assert reverse_both.by == "label"
    assert reverse_both.label == "张三"


def test_select_normalization_keeps_choose_unaffected() -> None:
    """归一化只作用于 select，不应改变 choose 字段。"""
    choose = parse_action(
        {"action": "choose", "ref": "e1", "option": "上海"}
    )
    assert choose.action == "choose"
    assert choose.option == "上海"

    select_by_value = parse_action(
        {"action": "select", "ref": "e1", "by": "value", "value": "sh"}
    )
    assert select_by_value.by == "value"
    assert select_by_value.value == "sh"


def test_ambiguous_fields_are_not_guessed() -> None:
    """有歧义的字段不自动猜测，继续交给报错重试。"""
    with pytest.raises(ActionParseError):
        parse_action({"action": "wait", "kind": "text", "value": 2})
    with pytest.raises(ActionParseError):
        parse_action({"action": "scroll", "direction": "to", "to": "element"})


def test_parse_actions_splits_batch_with_unsupported_top_level_steps() -> None:
    """batch 含合法顶层动作时应按原始顺序拆成单步动作。"""
    actions = parse_actions(
        {
            "action": "batch",
            "reason": "组合动作",
            "steps": [
                {"action": "navigate", "url": "https://x.test"},
                {"action": "scroll", "direction": "bottom"},
                {"action": "read", "kind": "text"},
            ],
        }
    )
    assert [type(action) for action in actions] == [
        NavigateAction,
        ScrollAction,
        type(actions[2]),
    ]
    assert actions[0].action == "navigate"
    assert actions[1].to == "bottom"
    assert actions[2].action == "read"
    assert actions[0].reason == "组合动作"


def test_parse_actions_splits_batch_over_twelve_steps() -> None:
    """超过 12 步的 batch 应拆分为单步动作。"""
    actions = parse_actions(
        {
            "action": "batch",
            "steps": [
                {"action": "wait", "seconds": 0} for _ in range(13)
            ],
        }
    )
    assert len(actions) == 13
    assert all(isinstance(action, WaitAction) for action in actions)


def test_parse_actions_rejects_invalid_substep_before_execution() -> None:
    """batch 子动作本身非法时整体报错，指出第几个子步骤和字段。"""
    with pytest.raises(ActionParseError) as exc_info:
        parse_actions(
            {
                "action": "batch",
                "steps": [
                    {"action": "navigate", "url": "https://x.test"},
                    {"action": "click"},
                ],
            }
        )
    message = str(exc_info.value)
    assert "第 2 个子步骤" in message
    assert "click" in message
    assert "ref" in message
    assert "缺少必填字段" in message


def test_parse_actions_rejects_nested_batch() -> None:
    """batch 子步骤不允许再嵌套 batch。"""
    with pytest.raises(ActionParseError) as exc_info:
        parse_actions(
            {
                "action": "batch",
                "steps": [
                    {
                        "action": "batch",
                        "steps": [{"action": "click", "ref": "e1"}],
                    }
                ],
            }
        )
    assert "嵌套 batch" in str(exc_info.value)


def test_parse_action_remains_strict_for_invalid_batch() -> None:
    """parse_action 保持严格校验，拆分由 parse_actions 负责。"""
    with pytest.raises(ActionParseError):
        parse_action(
            {
                "action": "batch",
                "steps": [{"action": "navigate", "url": "https://x.test"}],
            }
        )


class ScriptedParseLlm:
    """按顺序返回预设响应，用于解析熔断测试。"""

    def __init__(self, responses: list[dict]) -> None:
        self.responses = list(responses)
        self.calls = 0

    async def complete_json(self, **kwargs) -> dict:
        self.calls += 1
        return self.responses.pop(0)


class DummyDriver:
    """解析熔断测试不访问驱动。"""


def _runner(llm: ScriptedParseLlm) -> FlashRunner:
    return FlashRunner(
        driver=DummyDriver(),  # type: ignore[arg-type]
        llm=llm,  # type: ignore[arg-type]
        ocr_handler=None,
    )


@pytest.mark.asyncio
async def test_same_parse_error_three_times_opens_circuit() -> None:
    """同一类解析错误连续 3 次应提前熔断并保存统计与最后原始输出。"""
    llm = ScriptedParseLlm(
        [
            {"action": "click"},
            {"action": "click"},
            {"action": "click"},
            {"action": "finish", "status": "success", "summary": "不应到达"},
        ]
    )
    runner = _runner(llm)
    with pytest.raises(ActionParseCircuitOpen) as exc_info:
        await runner._ask_action(
            goal="x",
            snapshot=PageSnapshot(url="https://x.test", title="x"),
            last_result="",
        )
    assert llm.calls == 3
    assert "熔断" in exc_info.value.summary
    assert "连续 3 次" in exc_info.value.summary
    stats = runner._parse_failure_stats
    assert stats["total"] == 3
    assert stats["consecutive"] == 3
    assert stats["categories"]["click:ref:missing"] == 3
    assert '"action": "click"' in runner._last_raw_output


@pytest.mark.asyncio
async def test_five_different_parse_errors_open_circuit() -> None:
    """不同类别解析错误连续 5 次也应熔断。"""
    llm = ScriptedParseLlm(
        [
            {"action": "click"},
            {"action": "click", "ref": "e1", "evil": True},
            {"action": "scroll", "direction": "sideways"},
            {"action": "wait", "kind": "seconds", "seconds": "abc"},
            {"action": "read", "kind": "unknown_kind"},
            {"action": "finish", "status": "success", "summary": "不应到达"},
        ]
    )
    runner = _runner(llm)
    with pytest.raises(ActionParseCircuitOpen):
        await runner._ask_action(
            goal="x",
            snapshot=PageSnapshot(url="https://x.test", title="x"),
            last_result="",
        )
    assert llm.calls == 5
    assert runner._parse_failure_stats["total"] == 5


@pytest.mark.asyncio
async def test_parse_success_resets_consecutive_streak() -> None:
    """解析成功后应重置连续失败计数，避免误熔断。"""
    llm = ScriptedParseLlm(
        [
            {"action": "click"},
            {"action": "click"},
            {"action": "finish", "status": "success", "summary": "ok"},
        ]
    )
    runner = _runner(llm)
    actions = await runner._ask_action(
        goal="x",
        snapshot=PageSnapshot(url="https://x.test", title="x"),
        last_result="",
    )
    assert actions is not None
    assert isinstance(actions[0], FinishAction)
    assert runner._parse_consecutive_failures == 0
    assert runner._parse_failure_stats["total"] == 2
    assert runner._parse_failure_stats["consecutive"] == 0


def test_parse_actions_returns_single_action_list() -> None:
    """合法单动作经 parse_actions 返回单元素列表。"""
    actions = parse_actions({"action": "click", "ref": "e1"})
    assert len(actions) == 1
    assert isinstance(actions[0], ClickAction)
