"""MCP Trace 检查工具。"""

import json

from artemis_web.mcp.instance import mcp
from artemis_web.mcp.tools.task import error_json, get_registry
from artemis_web.trace.replay import TraceReplay


@mcp.tool()
async def web_inspect_trace(task_id: str, step: int | None = None) -> str:
    """查看任务执行 trace。

    Args:
        task_id: 任务 ID。
        step: 可选步骤序号；省略时返回全部步骤。
    """
    try:
        store = get_registry().store
        replay = TraceReplay(store)
        if step is None:
            return json.dumps(
                {
                    "task_id": task_id,
                    "status": store.read_status(task_id),
                    "steps": replay.list_steps(task_id),
                },
                ensure_ascii=False,
            )
        try:
            step_data = replay.get_step(task_id, step)
        except KeyError as error:
            return error_json("step_not_found", str(error))
        return json.dumps(
            {"task_id": task_id, "step": step_data},
            ensure_ascii=False,
        )
    except Exception as error:  # noqa: BLE001
        return error_json("inspect_trace_failed", str(error))
