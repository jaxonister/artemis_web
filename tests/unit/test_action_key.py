"""动作键与目标身份单元测试。"""

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.drivers.types import ElementDescriptor
from artemis_web.llm.schemas import (
    CheckAction,
    ClickAction,
    PressKeyAction,
    ReadAction,
    ScrollAction,
)


def _element(ref: str, *, name: str = "课程") -> ElementDescriptor:
    return ElementDescriptor(
        ref=ref,
        role="link",
        name=name,
        tag="a",
        xpath="/html/body/div[1]/a[2]",
    )


def test_action_key_ignores_ref() -> None:
    """同一元素换了 ref，动作键应保持一致。"""
    first_action = ClickAction(action="click", ref="e589")
    second_action = ClickAction(action="click", ref="e741")

    first_key = FlashRunner._action_key(
        action=first_action,
        target_element=_element("e589"),
    )
    second_key = FlashRunner._action_key(
        action=second_action,
        target_element=_element("e741"),
    )
    assert first_key == second_key
    assert first_key[1] is not None


def test_action_key_differs_for_different_elements() -> None:
    """不同元素即使同名，定位不同也应视为不同目标。"""
    first_key = FlashRunner._action_key(
        action=ClickAction(action="click", ref="e1"),
        target_element=_element("e1"),
    )
    other = _element("e2").model_copy(
        update={"xpath": "/html/body/div[2]/a[2]"}
    )
    second_key = FlashRunner._action_key(
        action=ClickAction(action="click", ref="e2"),
        target_element=other,
    )
    assert first_key != second_key


def test_action_key_without_target() -> None:
    """没有目标元素时身份位为 None。"""
    key = FlashRunner._action_key(
        action=ClickAction(action="click", ref="e1"),
        target_element=None,
    )
    assert key[1] is None


def test_action_key_differs_for_different_frames() -> None:
    """读取不同 frame 应视为不同动作，避免误判无进展。"""
    first_key = FlashRunner._action_key(
        action=ReadAction(kind="text", frame_index=1),
        target_element=None,
    )
    second_key = FlashRunner._action_key(
        action=ReadAction(kind="text", frame_index=2),
        target_element=None,
    )
    assert first_key != second_key


def test_action_key_includes_scroll_parameters() -> None:
    """不同滚动方向/目标/位移应生成不同动作键。"""
    first = FlashRunner._action_key(
        action=ScrollAction(direction="down", delta_y=600),
        target_element=None,
    )
    second = FlashRunner._action_key(
        action=ScrollAction(direction="down", delta_y=200),
        target_element=None,
    )
    third = FlashRunner._action_key(
        action=ScrollAction(direction="up", delta_y=600),
        target_element=None,
    )
    fourth = FlashRunner._action_key(
        action=ScrollAction(to="top"),
        target_element=None,
    )
    fifth = FlashRunner._action_key(
        action=ScrollAction(to="bottom"),
        target_element=None,
    )
    assert len({first, second, third, fourth, fifth}) == 5


def test_action_key_tracks_target_value_for_repeated_protection() -> None:
    """目标 value 变化应生成不同动作键，避免滑块连续按键被误判重复。"""
    action = PressKeyAction(key="ArrowLeft", ref="e1")
    value_100 = _element("e1").model_copy(
        update={"role": "slider", "tag": "input", "value": "100"}
    )
    value_99 = value_100.model_copy(update={"value": "99"})
    value_100_again = value_100.model_copy()

    assert FlashRunner._action_key(
        action=action, target_element=value_100
    ) != FlashRunner._action_key(action=action, target_element=value_99)
    assert FlashRunner._action_key(
        action=action, target_element=value_100
    ) == FlashRunner._action_key(action=action, target_element=value_100_again)


def test_action_key_tracks_target_checked_state() -> None:
    """目标 checked 状态变化也应视为不同动作键。"""
    action = CheckAction(checked=True, ref="e1")
    unchecked = _element("e1").model_copy(
        update={"role": "checkbox", "tag": "input", "checked": False}
    )
    checked = unchecked.model_copy(update={"checked": True})
    assert FlashRunner._action_key(
        action=action, target_element=unchecked
    ) != FlashRunner._action_key(action=action, target_element=checked)
