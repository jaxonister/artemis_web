"""Trace 记录与回放单元测试。"""

from pathlib import Path

from artemis_web.trace.recorder import TraceRecorder
from artemis_web.trace.replay import TraceReplay
from artemis_web.trace.store import TraceStore


def test_trace_recorder_writes_step(tmp_path: Path) -> None:
    """记录的步骤应可通过回放读取。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    recorder = TraceRecorder(store, task_id)
    recorder.record_step(
        index=1,
        action={"action": "click", "ref": "e1"},
        result={"status": "ok"},
        before_url="a",
        after_url="b",
    )
    steps = TraceReplay(store).list_steps(task_id)
    assert steps[0]["index"] == 1
    assert steps[0]["after_url"] == "b"


def test_trace_recorder_writes_metadata_and_dom(tmp_path: Path) -> None:
    """步骤应记录定位策略、感知元数据与 DOM 快照。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    recorder = TraceRecorder(store, task_id)
    recorder.record_step(
        index=1,
        action={"action": "click", "ref": "e1"},
        result={"status": "ok"},
        before_url="a",
        after_url="b",
        strategy="role_exact",
        perception={"extracted_count": 1},
        elements=[{"ref": "e1", "name": "登录"}],
    )
    step = TraceReplay(store).get_step(task_id, 1)
    assert step["strategy"] == "role_exact"
    assert step["perception"]["extracted_count"] == 1
    assert (store.task_dir(task_id) / "dom" / "0001.json").exists()


def test_trace_replay_get_step(tmp_path: Path) -> None:
    """应能按序号读取单步详情。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    recorder = TraceRecorder(store, task_id)
    recorder.record_step(
        index=1,
        action={"action": "wait"},
        result={"status": "ok"},
        before_url="a",
        after_url="a",
    )
    step = TraceReplay(store).get_step(task_id, 1)
    assert step["action"]["action"] == "wait"
