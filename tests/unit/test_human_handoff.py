"""人机协同恢复逻辑单元测试。"""

import asyncio

import pytest

from artemis_web.constants import TaskStatus
from artemis_web.runtime.human_handoff import HumanHandoff
from artemis_web.trace.store import TraceStore


@pytest.mark.asyncio
async def test_resume_in_same_process(tmp_path) -> None:
    """同进程恢复应直接唤醒等待中的任务。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    handoff = HumanHandoff(store=store)
    waiter = asyncio.create_task(
        handoff.wait_for_human(
            task_id=task_id,
            message="需要验证码",
            timeout_seconds=5,
        )
    )
    for _ in range(50):
        status = store.read_status(task_id)
        if status.get("status") == TaskStatus.WAITING_FOR_HUMAN.value:
            break
        await asyncio.sleep(0.05)

    assert handoff.resume(task_id) is True
    await waiter
    assert (
        store.read_status(task_id)["status"]
        == TaskStatus.RUNNING.value
    )


@pytest.mark.asyncio
async def test_resume_flag_for_cross_process(tmp_path) -> None:
    """跨进程恢复应写入并消费 resume.flag。"""
    store = TraceStore(tmp_path)
    task_id = store.create_task()
    store.write_status(
        task_id=task_id,
        status=TaskStatus.WAITING_FOR_HUMAN,
        message="需要人工处理",
    )
    handoff = HumanHandoff(store=store)
    resume_flag = store.task_dir(task_id) / "resume.flag"

    assert handoff.resume(task_id) is True
    assert resume_flag.exists()

    await handoff.wait_for_human(
        task_id=task_id,
        message="需要人工处理",
        timeout_seconds=2,
    )
    assert not resume_flag.exists()
    assert (
        store.read_status(task_id)["status"]
        == TaskStatus.RUNNING.value
    )
