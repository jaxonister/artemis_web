"""固定脚本回放：按已有 trace 执行，不调用 LLM。

用于把一次成功任务沉淀为可重复执行的脚本；任一步失败即停止，
由调用方决定是否重新交给 AI 规划。
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from artemis_web.agents.flash.runner import FlashRunner
from artemis_web.constants import TaskStatus
from artemis_web.drivers.playwright_driver import PlaywrightDriver
from artemis_web.drivers.types import ActionError, ElementDescriptor, PageSnapshot
from artemis_web.llm.parser import ActionParseError
from artemis_web.llm.schemas import (
    FinishAction,
    RequestHumanAction,
    parse_action,
)


class _NoopLLM:
    """回放不调用模型，仅满足 FlashRunner 的构造类型。"""

    async def complete_json(self, **kwargs: Any) -> dict:
        raise RuntimeError("回放模式不调用 LLM")


@dataclass(slots=True)
class ReplayResult:
    """回放结果。"""

    status: str
    steps: int
    message: str

    def to_dict(self) -> dict:
        """转为可序列化字典。"""
        return {
            "status": self.status,
            "steps": self.steps,
            "message": self.message,
        }


class ScriptRunner:
    """按 trace 顺序执行动作，不进行页面观察与 LLM 决策。"""

    def __init__(
        self,
        *,
        driver: PlaywrightDriver,
        steps: list[dict],
        task_id: str = "replay",
        trace_dir: Path | None = None,
    ) -> None:
        self._steps = steps
        self._executor = FlashRunner(
            driver=driver,
            llm=_NoopLLM(),
            task_id=task_id,
            trace_dir=trace_dir,
        )

    async def run(self) -> ReplayResult:
        """执行全部步骤，直到 finish、失败或脚本结束。"""
        executed = 0
        for step in self._steps:
            action_data = step.get("action") or {}
            if not action_data:
                continue
            try:
                action = parse_action(action_data)
            except ActionParseError as error:
                return ReplayResult(
                    status=TaskStatus.FAILED.value,
                    steps=executed,
                    message=f"动作解析失败：{error}",
                )
            if isinstance(action, FinishAction):
                return ReplayResult(
                    status=(
                        TaskStatus.SUCCESS.value
                        if action.status == "success"
                        else TaskStatus.FAILED.value
                    ),
                    steps=executed,
                    message=action.summary,
                )
            if isinstance(action, RequestHumanAction):
                return ReplayResult(
                    status=TaskStatus.FAILED.value,
                    steps=executed,
                    message=f"脚本需要人工处理：{action.message}",
                )
            snapshot = self._snapshot_for(step)
            try:
                await self._executor._execute(
                    action=action,
                    snapshot=snapshot,
                )
            except ActionError as error:
                return ReplayResult(
                    status=TaskStatus.FAILED.value,
                    steps=executed + 1,
                    message=(
                        f"第 {step.get('index', executed + 1)} 步失败"
                        f"[{error.error_type.value}]：{error.message}"
                    ),
                )
            except Exception as error:  # noqa: BLE001
                return ReplayResult(
                    status=TaskStatus.FAILED.value,
                    steps=executed + 1,
                    message=(
                        f"第 {step.get('index', executed + 1)} 步异常："
                        f"{error}"
                    ),
                )
            executed += 1
        return ReplayResult(
            status=TaskStatus.FAILED.value,
            steps=executed,
            message="脚本中没有 finish 动作",
        )

    @staticmethod
    def _snapshot_for(step: dict) -> PageSnapshot:
        """用记录的目标元素构造最小快照，供执行器解析 ref。"""
        elements: list[ElementDescriptor] = []
        seen: set[str] = set()
        candidates = [step.get("target")] + list(
            step.get("targets") or []
        )
        for item in candidates:
            if not isinstance(item, dict):
                continue
            ref = str(item.get("ref") or "")
            if not ref or ref in seen:
                continue
            seen.add(ref)
            try:
                elements.append(ElementDescriptor(**item))
            except Exception:  # noqa: BLE001
                continue
        return PageSnapshot(
            url=str(step.get("before_url") or ""),
            title="",
            elements=elements,
        )


def load_replay_steps(task_dir: Path) -> list[dict]:
    """读取任务 trace 作为回放步骤。"""
    trace_path = Path(task_dir) / "trace.json"
    if not trace_path.exists():
        return []
    return json.loads(trace_path.read_text(encoding="utf-8"))
