"""定位器名称与控件签名校验单元测试。"""

from artemis_web.drivers.types import ElementDescriptor
from artemis_web.perception.locators import (
    _control_signature_matches,
    _matches_descriptor_name,
    _name_matches,
)


def test_name_matches_exact_and_contains() -> None:
    """名称应支持精确匹配与包含匹配。"""
    assert _name_matches("Street:", ["Street:"])
    assert _name_matches("Street:", ["Billing Street:"])
    assert not _name_matches("Street:", ["City:"])
    assert _name_matches("", ["任意"])


def test_descriptor_name_prefers_page_names() -> None:
    """页面可读名称时必须按页面名称校验，不能被描述符 label 覆盖。"""
    assert not _matches_descriptor_name(
        "Street:",
        ["City:"],
        descriptor_label="Street:",
    )
    assert _matches_descriptor_name(
        "Street:",
        ["Street:"],
        descriptor_label="City:",
    )


def test_descriptor_name_falls_back_to_descriptor_label() -> None:
    """页面读不到名称时使用 element.label 校验；都为空则视为壳结构匹配。"""
    assert _matches_descriptor_name(
        "备注",
        [],
        descriptor_label="备注",
    )
    assert not _matches_descriptor_name(
        "备注",
        [],
        descriptor_label="其他",
    )
    assert _matches_descriptor_name("备注", [], descriptor_label="")


def test_control_signature_matches_tag_and_type() -> None:
    """控件签名应校验 tag 与 type，并兼容缺省描述符字段。"""
    textarea = ElementDescriptor(
        ref="e1",
        tag="textarea",
        type="textarea",
    )
    assert _control_signature_matches(
        textarea,
        {"tag": "textarea", "type": "textarea"},
    )
    assert not _control_signature_matches(
        textarea,
        {"tag": "input", "type": "text"},
    )

    text_input = ElementDescriptor(
        ref="e2",
        tag="input",
        type="text",
    )
    assert _control_signature_matches(
        text_input,
        {"tag": "input", "type": "text"},
    )
    assert not _control_signature_matches(
        text_input,
        {"tag": "input", "type": "password"},
    )

    generic_select = ElementDescriptor(
        ref="e3",
        tag="select",
        type="select",
    )
    assert _control_signature_matches(
        generic_select,
        {"tag": "select", "type": "select-one"},
    )
    assert not _control_signature_matches(
        ElementDescriptor(ref="e4", tag="select", type="select-one"),
        {"tag": "select", "type": "select-multiple"},
    )

    empty_descriptor = ElementDescriptor(ref="e5")
    assert _control_signature_matches(
        empty_descriptor,
        {"tag": "div", "type": ""},
    )
