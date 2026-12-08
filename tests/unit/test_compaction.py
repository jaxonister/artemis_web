"""历史压缩单元测试。"""

from artemis_web.memory.compaction import compact_transcript
from artemis_web.memory.transcript import StepRecord


def _steps(count: int) -> list[StepRecord]:
    return [
        StepRecord(
            index=index,
            action={"action": "click", "ref": f"e{index}"},
            status="ok",
            message=f"第{index}步完成",
        )
        for index in range(1, count + 1)
    ]


def test_compact_keeps_recent_steps_full() -> None:
    """最近步骤保留完整动作 JSON，较早步骤压缩为一行。"""
    text = compact_transcript(_steps(5), recent=2)
    lines = text.splitlines()
    assert len(lines) == 5
    assert lines[0] == "1. click e1 → ok"
    assert '"ref": "e4"' in lines[3]
    assert "第4步完成" in lines[3]
    assert '"ref": "e5"' in lines[4]
    assert "第5步完成" in lines[4]


def test_compact_empty_returns_empty_string() -> None:
    """没有步骤时返回空字符串。"""
    assert compact_transcript([], recent=5) == ""
