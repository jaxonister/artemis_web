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
    assert lines[0] == "1. click e1 → ok 第1步完成"
    assert '"ref": "e4"' in lines[3]
    assert "第4步完成" in lines[3]
    assert '"ref": "e5"' in lines[4]
    assert "第5步完成" in lines[4]


def test_compact_old_step_keeps_value_target_and_memory() -> None:
    """较早的填写步骤应保留目标、填写值、结果与模型记忆。"""
    steps = [
        StepRecord(
            index=1,
            action={"action": "fill", "ref": "e1", "text": "嵌入式"},
            status="ok",
            message="成功",
            memory="已填写需求名称",
            target={
                "role": "textbox",
                "name": "请输入需求名称",
                "placeholder": "请输入需求名称",
            },
        ),
        StepRecord(
            index=2,
            action={"action": "click", "ref": "e2"},
            status="ok",
            message="成功",
        ),
    ]
    text = compact_transcript(steps, recent=1)
    first_line = text.splitlines()[0]
    assert 'textbox "请输入需求名称"' in first_line
    assert '= "嵌入式"' in first_line
    assert "成功" in first_line
    assert "[memory: 已填写需求名称]" in first_line


def test_compact_old_step_masks_password_value() -> None:
    """密码字段旧步骤摘要不得暴露明文。"""
    steps = [
        StepRecord(
            index=1,
            action={"action": "fill", "ref": "e1", "text": "hogwarts"},
            status="ok",
            target={
                "role": "textbox",
                "name": "密码",
                "placeholder": "密码",
                "type": "password",
            },
        ),
        StepRecord(
            index=2,
            action={"action": "click", "ref": "e2"},
            status="ok",
        ),
    ]
    text = compact_transcript(steps, recent=1)
    assert "hogwarts" not in text
    assert '= "***"' in text


def test_compact_recent_step_includes_memory() -> None:
    """最近步骤完整 JSON 后应附带模型记忆。"""
    steps = [
        StepRecord(
            index=1,
            action={"action": "fill", "ref": "e1", "text": "嵌入式"},
            status="ok",
            message="成功",
            memory="需求名称已填写",
        )
    ]
    text = compact_transcript(steps, recent=5)
    assert '"text": "嵌入式"' in text
    assert "[memory: 需求名称已填写]" in text


def test_compact_empty_returns_empty_string() -> None:
    """没有步骤时返回空字符串。"""
    assert compact_transcript([], recent=5) == ""
