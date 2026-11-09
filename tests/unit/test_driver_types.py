"""驱动数据模型单元测试。"""

from artemis_web.drivers.types import ElementDescriptor, PageSnapshot


def test_element_descriptor_defaults() -> None:
    """元素描述符应提供合理的默认值。"""
    element = ElementDescriptor(ref="e1", role="button", name="登录")
    assert element.tag == ""
    assert element.frame_index == 0
    assert element.is_visible is True
    assert element.is_enabled is True


def test_page_snapshot_holds_elements() -> None:
    """页面快照应保存 URL、标题与元素列表。"""
    snapshot = PageSnapshot(url="https://x.test", title="T", elements=[])
    assert snapshot.url == "https://x.test"
    assert snapshot.title == "T"
    assert snapshot.elements == []
