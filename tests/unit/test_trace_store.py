"""Trace 存储单元测试。"""

from pathlib import Path

import pytest

from artemis_web.trace.store import TraceStore


def test_trace_store_creates_layout(tmp_path: Path) -> None:
    """创建任务时应生成标准目录结构。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    task_dir = store.task_dir(task_id)
    assert (task_dir / "status.json").exists()
    assert (task_dir / "steps").is_dir()
    assert (task_dir / "screenshots").is_dir()
    assert store.read_status(task_id)["task_id"] == task_id


def test_trace_store_lists_tasks(tmp_path: Path) -> None:
    """列表应返回所有任务。"""
    store = TraceStore(tmp_path)
    first = store.create_task()
    second = store.create_task()
    task_ids = {task["task_id"] for task in store.list_tasks()}
    assert {first, second} <= task_ids


def test_trace_store_rejects_path_traversal(tmp_path: Path) -> None:
    """任务 ID 不允许路径穿越。"""
    store = TraceStore(tmp_path)
    with pytest.raises(ValueError):
        store.task_dir("../escape")
