"""iframe 帧元数据与提示词展示单元测试。"""

from artemis_web.drivers.types import (
    ElementDescriptor,
    FrameDescriptor,
    PageSnapshot,
)
from artemis_web.llm.prompts import (
    build_user_prompt,
    format_elements,
    format_frames,
)
from artemis_web.llm.schemas import ReadAction, parse_action


def test_frame_descriptor_and_snapshot_defaults() -> None:
    """FrameDescriptor/PageSnapshot 应输出 frames 列表并保留默认值。"""
    snapshot = PageSnapshot(url="https://x.test", title="页面")
    assert snapshot.frames == []
    main = FrameDescriptor(frame_index=0, url="https://x.test")
    assert main.parent_frame_index is None
    assert main.depth == 0
    assert main.bbox is None
    child = FrameDescriptor(
        frame_index=1,
        parent_frame_index=0,
        depth=1,
        name="child",
        id="child-frame",
        src="child.html",
        srcdoc="<button>子</button>",
        url="https://x.test/child.html",
    )
    snapshot.frames = [main, child]
    data = snapshot.model_dump()
    assert data["frames"][1]["frame_index"] == 1
    assert data["frames"][1]["parent_frame_index"] == 0
    assert data["frames"][1]["srcdoc"] == "<button>子</button>"


def test_format_frames_only_for_child_frames() -> None:
    """只有主页面时不输出 iframe 信息，避免常规提示词变长。"""
    main_only = [FrameDescriptor(frame_index=0, url="https://x.test")]
    assert format_frames(main_only) == ""
    prompt = build_user_prompt(
        goal="g",
        url="https://x.test",
        title="t",
        elements=[],
        transcript_text="",
        last_result="",
        frames=main_only,
    )
    assert "iframe" not in prompt

    nested = main_only + [
        FrameDescriptor(
            frame_index=1,
            parent_frame_index=0,
            depth=1,
            name="child",
            src="child.html",
            srcdoc="<button>子</button>",
        )
    ]
    text = format_frames(nested)
    assert "iframe 信息" in text
    assert "[frame=1]" in text
    assert "parent=0" in text
    assert 'name="child"' in text
    assert 'src="child.html"' in text
    assert "srcdoc=" in text

    prompt = build_user_prompt(
        goal="g",
        url="https://x.test",
        title="t",
        elements=[ElementDescriptor(ref="e1", name="按钮", frame_index=1)],
        transcript_text="",
        last_result="",
        frames=nested,
    )
    assert "iframe 信息" in prompt
    assert "(frame=1)" in prompt


def test_format_elements_marks_iframe_elements() -> None:
    """iframe 内元素应标注 (frame=N)。"""
    text = format_elements(
        [
            ElementDescriptor(
                ref="e1",
                role="button",
                name="子按钮",
                frame_index=2,
            )
        ]
    )
    assert "(frame=2)" in text


def test_read_action_supports_frame_kind() -> None:
    """ReadAction 应支持 kind=frame。"""
    action = parse_action({"action": "read", "kind": "frame"})
    assert isinstance(action, ReadAction)
    assert action.kind == "frame"
    single = parse_action(
        {"action": "read", "kind": "frame", "frame_index": 1}
    )
    assert single.frame_index == 1
