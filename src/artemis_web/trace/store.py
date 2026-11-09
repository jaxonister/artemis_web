"""Trace 目录与状态管理。"""

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from artemis_web.constants import TaskStatus


def atomic_write_json(path: Path, data: Any) -> None:
    """原子写入 JSON 文件。

    :param path: 目标文件路径。
    :param data: 可序列化数据。
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary_path.replace(path)


class TraceStore:
    """管理 traces/<task_id>/ 目录。"""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def create_task(self) -> str:
        """创建一个新任务目录。

        :return: 任务 ID。
        """
        task_id = f"web_{int(time.time())}_{uuid.uuid4().hex[:8]}"
        task_dir = self.task_dir(task_id)
        (task_dir / "steps").mkdir(parents=True, exist_ok=True)
        (task_dir / "screenshots").mkdir(parents=True, exist_ok=True)
        (task_dir / "dom").mkdir(parents=True, exist_ok=True)
        (task_dir / "trace.json").write_text("[]", encoding="utf-8")
        self.write_status(task_id=task_id, status=TaskStatus.PENDING)
        return task_id

    def task_dir(self, task_id: str) -> Path:
        """返回任务目录。

        :raises ValueError: 任务 ID 含路径穿越字符时。
        """
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", task_id) or task_id in {
            ".",
            "..",
        }:
            raise ValueError(f"非法任务 ID：{task_id}")
        return self.root / task_id

    def write_status(
        self,
        *,
        task_id: str,
        status: TaskStatus | str,
        **extra: Any,
    ) -> None:
        """写入任务状态文件。"""
        status_value = status.value if isinstance(status, TaskStatus) else str(status)
        existing = self.read_status(task_id)
        payload = {
            **existing,
            "task_id": task_id,
            "status": status_value,
            "updated_at": time.time(),
            **extra,
        }
        atomic_write_json(self.task_dir(task_id) / "status.json", payload)

    def read_status(self, task_id: str) -> dict:
        """读取任务状态。"""
        status_path = self.task_dir(task_id) / "status.json"
        if not status_path.exists():
            return {}
        return json.loads(status_path.read_text(encoding="utf-8"))

    def list_tasks(self) -> list[dict]:
        """列出所有任务状态，按更新时间倒序。"""
        tasks: list[dict] = []
        for child in self.root.iterdir():
            if not child.is_dir():
                continue
            status_path = child / "status.json"
            if not status_path.exists():
                continue
            try:
                tasks.append(json.loads(status_path.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
        tasks.sort(key=lambda item: item.get("updated_at", 0), reverse=True)
        return tasks
