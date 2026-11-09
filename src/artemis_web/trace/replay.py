"""Trace 回放读取。"""

import json
from pathlib import Path

from artemis_web.trace.store import TraceStore


class TraceReplay:
    """读取任务 trace 以支持回放与检查。"""

    def __init__(self, store: TraceStore) -> None:
        self._store = store

    def list_steps(self, task_id: str) -> list[dict]:
        """返回任务的全部步骤。"""
        trace_path = self._store.task_dir(task_id) / "trace.json"
        if not trace_path.exists():
            return []
        return json.loads(trace_path.read_text(encoding="utf-8"))

    def get_step(self, task_id: str, index: int) -> dict:
        """返回指定序号步骤。

        :raises KeyError: 步骤不存在时。
        """
        step_path = (
            self._store.task_dir(task_id) / "steps" / f"{index:04d}.json"
        )
        if step_path.exists():
            return json.loads(step_path.read_text(encoding="utf-8"))
        for step in self.list_steps(task_id):
            if step.get("index") == index:
                return step
        raise KeyError(f"任务 {task_id} 不存在步骤 {index}")
