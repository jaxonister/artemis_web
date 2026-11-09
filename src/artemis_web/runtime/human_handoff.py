"""人机协同时的暂停与恢复。"""

import asyncio
import time

from artemis_web.config.constants import DEFAULT_HUMAN_HANDOFF_TIMEOUT_SECONDS
from artemis_web.constants import TaskStatus
from artemis_web.trace.store import TraceStore


class HumanHandoff:
    """为每个任务维护一个等待人工处理的事件。"""

    def __init__(self, *, store: TraceStore) -> None:
        self._store = store
        self._events: dict[str, asyncio.Event] = {}

    async def wait_for_human(
        self,
        *,
        task_id: str,
        message: str,
        timeout_seconds: float = DEFAULT_HUMAN_HANDOFF_TIMEOUT_SECONDS,
    ) -> None:
        """暂停任务直到收到恢复信号或超时。

        :param task_id: 任务 ID。
        :param message: 给人工处理的提示信息。
        :param timeout_seconds: 最长等待秒数。
        :raises TimeoutError: 超过等待时限时。
        """
        event = asyncio.Event()
        self._events[task_id] = event
        resume_flag = self._store.task_dir(task_id) / "resume.flag"
        self._store.write_status(
            task_id=task_id,
            status=TaskStatus.WAITING_FOR_HUMAN,
            message=message,
        )
        deadline = time.monotonic() + timeout_seconds
        try:
            while not event.is_set():
                if resume_flag.exists():
                    resume_flag.unlink(missing_ok=True)
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._store.write_status(
                        task_id=task_id,
                        status=TaskStatus.FAILED,
                        summary="人工接管超时",
                        error="human_handoff_timeout",
                    )
                    raise TimeoutError("人工接管超时")
                try:
                    await asyncio.wait_for(
                        event.wait(),
                        timeout=min(0.5, remaining),
                    )
                except asyncio.TimeoutError:
                    continue
            self._store.write_status(
                task_id=task_id,
                status=TaskStatus.RUNNING,
                message="人工接管完成，继续执行",
            )
        finally:
            resume_flag.unlink(missing_ok=True)
            self._events.pop(task_id, None)

    def resume(self, task_id: str) -> bool:
        """恢复等待中的任务。

        同进程内直接唤醒事件；跨进程（CLI）则写入 resume.flag 由任务轮询。

        :return: 是否确实处于等待状态。
        """
        event = self._events.get(task_id)
        if event is not None:
            event.set()
            return True
        status = self._store.read_status(task_id)
        if status.get("status") != TaskStatus.WAITING_FOR_HUMAN.value:
            return False
        task_dir = self._store.task_dir(task_id)
        if not task_dir.exists():
            return False
        (task_dir / "resume.flag").write_text("resume", encoding="utf-8")
        return True

    def is_waiting(self, task_id: str) -> bool:
        """判断任务是否正在等待人工。"""
        event = self._events.get(task_id)
        return event is not None and not event.is_set()
