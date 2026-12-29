"""Trace 步骤记录。"""

import json
import time
from pathlib import Path
from typing import Any, Protocol

from artemis_web.constants import TaskStatus
from artemis_web.trace.store import TraceStore, atomic_write_json


class RunResultLike(Protocol):
    """finalize 接受的最小结果协议。"""

    status: TaskStatus
    summary: str
    steps: int
    error: str | None
    started_at: float
    finished_at: float
    duration_ms: int
    model: str
    browser_engine: str
    headless: bool
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class TraceRecorder:
    """把执行步骤写入 trace.json 与单步文件。"""

    def __init__(self, store: TraceStore, task_id: str) -> None:
        self._store = store
        self._task_id = task_id

    def record_step(
        self,
        *,
        index: int,
        action: dict,
        result: dict,
        before_url: str,
        after_url: str,
        target: dict | None = None,
        strategy: str = "",
        perception: dict | None = None,
        elements: list[dict] | None = None,
        assertion: dict | None = None,
        targets: list[dict] | None = None,
        alerts: list[dict] | None = None,
        started_at: float = 0.0,
        duration_ms: int = 0,
        timings: dict | None = None,
    ) -> None:
        """记录一步执行。"""
        task_dir = self._store.task_dir(self._task_id)
        trace_path = task_dir / "trace.json"
        steps: list[dict[str, Any]] = []
        if trace_path.exists():
            steps = json.loads(trace_path.read_text(encoding="utf-8"))
        record = {
            "index": index,
            "action": action,
            "target": target or {},
            "targets": targets or [],
            "result": result,
            "before_url": before_url,
            "after_url": after_url,
            "strategy": strategy,
            "perception": perception or {},
            "assertion": assertion,
            "alerts": alerts or [],
            "started_at": started_at,
            "duration_ms": duration_ms,
            "timings": timings or {},
            "timestamp": time.time(),
        }
        steps = [
            existing
            for existing in steps
            if int(existing.get("index", 0) or 0) != index
        ]
        steps.append(record)
        steps.sort(key=lambda item: int(item.get("index", 0) or 0))
        atomic_write_json(trace_path, steps)
        atomic_write_json(task_dir / "steps" / f"{index:04d}.json", record)
        if elements is not None:
            atomic_write_json(
                task_dir / "dom" / f"{index:04d}.json",
                {"index": index, "elements": elements},
            )

    def save_screenshot(self, *, index: int, content: bytes) -> Path:
        """保存步骤截图。"""
        screenshot_path = (
            self._store.task_dir(self._task_id)
            / "screenshots"
            / f"{index:04d}.png"
        )
        screenshot_path.parent.mkdir(parents=True, exist_ok=True)
        screenshot_path.write_bytes(content)
        return screenshot_path

    def finalize(self, *, result: RunResultLike) -> None:
        """写入任务最终状态。"""
        failure_scene = getattr(result, "failure_scene", None)
        extra: dict[str, Any] = {}
        if failure_scene:
            extra["failure_scene"] = failure_scene
        parse_stats = getattr(result, "parse_failure_stats", None)
        if parse_stats:
            extra["parse_failure_stats"] = parse_stats
        last_raw_output = getattr(result, "last_raw_output", "")
        if last_raw_output:
            extra["last_raw_output"] = last_raw_output
        self._store.write_status(
            task_id=self._task_id,
            status=result.status,
            summary=result.summary,
            steps=result.steps,
            error=result.error,
            started_at=result.started_at,
            finished_at=result.finished_at,
            duration_ms=result.duration_ms,
            model=result.model,
            browser_engine=result.browser_engine,
            headless=result.headless,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens,
            total_tokens=result.total_tokens,
            **extra,
        )
